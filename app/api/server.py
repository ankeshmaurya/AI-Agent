from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from collections import defaultdict

from flask import Flask, jsonify, render_template, request
from pathlib import Path
from flask_socketio import SocketIO, join_room

from app.agents.planner import PlannerContext, PlannerDecision, ToolUsingPlanner
from app.graph.factory import create_graph_app
from app.graph.nodes import GraphDependencies
from app.graph.state import AgentGraphState, AuditState, Channel, TicketPriority, TicketState
from app.memory import MemoryAugmentedResolver, MemoryStore


class MetricsTracker:
    """Simple in-memory metrics tracker."""
    
    def __init__(self):
        self.total_tickets = 0
        self.resolved_tickets = 0
        self.failed_tickets = 0
        self.response_times = []
        self.ticket_statuses = {}
        
    def add_ticket(self, ticket_id: str, customer_id: str):
        self.total_tickets += 1
        self.ticket_statuses[ticket_id] = {
            'customer_id': customer_id,
            'status': 'processing',
            'created_at': datetime.now(timezone.utc)
        }
    
    def complete_ticket(self, ticket_id: str, status: str, response_time: float | None = None):
        if ticket_id in self.ticket_statuses:
            self.ticket_statuses[ticket_id]['status'] = status
            if response_time:
                self.response_times.append(response_time)
            
            if status == 'resolved':
                self.resolved_tickets += 1
            elif status == 'escalated':
                self.failed_tickets += 1
    
    def get_stats(self) -> dict:
        active = sum(1 for t in self.ticket_statuses.values() if t['status'] == 'processing')
        avg_response = sum(self.response_times) / len(self.response_times) if self.response_times else 0
        resolution_rate = (self.resolved_tickets / self.total_tickets * 100) if self.total_tickets > 0 else 0
        
        return {
            'total': self.total_tickets,
            'resolved': self.resolved_tickets,
            'processing': active,
            'failed': self.failed_tickets,
            'avgResponseTime': avg_response,
            'resolutionRate': resolution_rate,
        }


def _parse_state(payload: dict[str, Any]) -> AgentGraphState:
    ticket = TicketState(
        ticket_id=payload.get("ticket_id") or f"tkt_{uuid4().hex[:10]}",
        customer_id=payload["customer_id"],
        channel=Channel(payload.get("channel", "chat")),
        message=payload["message"],
        created_at=datetime.now(timezone.utc),
        priority=TicketPriority(payload.get("priority", "medium")),
    )

    return AgentGraphState(
        ticket=ticket,
        audit=AuditState(trace_id=payload.get("trace_id") or f"trc_{uuid4().hex[:12]}"),
    )


def _normalize_state(raw_state: Any) -> AgentGraphState:
    if isinstance(raw_state, AgentGraphState):
        return raw_state
    return AgentGraphState.model_validate(raw_state)


def _build_planner_context(payload: dict[str, Any], ticket_id: str) -> PlannerContext:
    return PlannerContext(
        ticket_id=ticket_id,
        customer_id=payload["customer_id"],
        message=payload["message"],
        metadata=payload.get("metadata"),
    )


def create_app(
    dependencies: GraphDependencies,
    planner: ToolUsingPlanner | None = None,
    memory: MemoryStore | None = None,
    memory_resolver: MemoryAugmentedResolver | None = None,
) -> tuple[Flask, SocketIO]:
    template_root = Path(__file__).resolve().parents[1] / "dashboard" / "templates"
    app = Flask(__name__, template_folder=str(template_root))
    app.config["SECRET_KEY"] = "dev-secret-change-me"

    socketio = SocketIO(app, cors_allowed_origins="*")
    graph = create_graph_app(dependencies)
    metrics = MetricsTracker()

    @socketio.on("subscribe_ticket")
    def subscribe_ticket(data: dict[str, Any]) -> None:
        ticket_id = data.get("ticket_id")
        if ticket_id:
            join_room(f"ticket:{ticket_id}")

    @socketio.on("subscribe_dashboard")
    def subscribe_dashboard(_: dict[str, Any] | None = None) -> None:
        join_room("dashboard:live")

    @app.post("/v1/workflows/run")
    def run_workflow():
        payload = request.get_json(force=True, silent=False)
        initial_state = _parse_state(payload)
        
        # Track ticket
        metrics.add_ticket(initial_state.ticket.ticket_id, initial_state.ticket.customer_id)
        start_time = datetime.now(timezone.utc)

        planner_decision: PlannerDecision | None = None
        if planner is not None:
            planner_context = _build_planner_context(payload, initial_state.ticket.ticket_id)
            planner_decision = planner.plan(planner_context)
            socketio.emit(
                "workflow.planner_started",
                {
                    "ticket_id": initial_state.ticket.ticket_id,
                    "trace_id": initial_state.audit.trace_id,
                    "confidence": planner_decision.confidence,
                },
                room=f"ticket:{initial_state.ticket.ticket_id}",
            )
            socketio.emit(
                "workflow.planner_completed",
                {
                    "ticket_id": initial_state.ticket.ticket_id,
                    "trace_id": initial_state.audit.trace_id,
                    "tool_name": planner_decision.tool_name.value if planner_decision.tool_name else None,
                    "confidence": planner_decision.confidence,
                },
                room=f"ticket:{initial_state.ticket.ticket_id}",
            )

            if planner_decision.tool_name is not None and planner_decision.final_answer is not None:
                initial_state.outputs.internal_notes = planner_decision.reasoning

        socketio.emit(
            "workflow.started",
            {
                "ticket_id": initial_state.ticket.ticket_id,
                "trace_id": initial_state.audit.trace_id,
            },
            room=f"ticket:{initial_state.ticket.ticket_id}",
        )

        final_state = None
        for state_value in graph.stream(initial_state, stream_mode="values"):
            final_state = _normalize_state(state_value)
            socketio.emit(
                "workflow.node_update",
                {
                    "ticket_id": initial_state.ticket.ticket_id,
                    "trace_id": initial_state.audit.trace_id,
                    "node": final_state.control.current_node,
                    "terminal_state": (
                        final_state.control.terminal_state.value if final_state.control.terminal_state else None
                    ),
                },
                room=f"ticket:{initial_state.ticket.ticket_id}",
            )

        if final_state is None:
            final_state = _normalize_state(graph.invoke(initial_state))

        # Calculate response time
        end_time = datetime.now(timezone.utc)
        response_time = (end_time - start_time).total_seconds()
        
        # Update metrics
        terminal_status = final_state.control.terminal_state.value if final_state.control.terminal_state else 'resolved'
        metrics.complete_ticket(final_state.ticket.ticket_id, terminal_status, response_time)

        socketio.emit(
            "workflow.completed",
            {
                "ticket_id": final_state.ticket.ticket_id,
                "trace_id": final_state.audit.trace_id,
                "terminal_state": terminal_status,
            },
            room=f"ticket:{final_state.ticket.ticket_id}",
        )
        socketio.emit(
            "dashboard.ticket_finished",
            {
                "ticket_id": final_state.ticket.ticket_id,
                "terminal_state": terminal_status,
            },
            room="dashboard:live",
        )

        return jsonify(
            {
                "ticket_id": final_state.ticket.ticket_id,
                "trace_id": final_state.audit.trace_id,
                "terminal_state": terminal_status,
                "response_time": response_time,
                "planner": planner_decision.model_dump() if planner_decision else None,
                "final_response": final_state.outputs.final_response,
                "retries_used": final_state.control.retries_used,
                "tool_calls": [call.model_dump() for call in final_state.tool_calls.calls],
            }
        )

    @app.post("/v1/planner/run")
    def run_planner():
        if planner is None:
            return jsonify({"error": "planner_not_configured"}), 503

        payload = request.get_json(force=True, silent=False)
        ticket_id = payload.get("ticket_id") or f"tkt_{uuid4().hex[:10]}"
        decision = planner.plan(_build_planner_context(payload, ticket_id))
        return jsonify(decision.model_dump())

    @app.get("/v1/health")
    def health():
        return jsonify({"status": "ok"})

    @app.get("/v1/metrics")
    def get_metrics():
        return jsonify(metrics.get_stats())

    @app.get("/v1/memory/stats")
    def memory_stats():
        if memory is None:
            return jsonify({"error": "memory_not_configured"}), 503
        
        stats = memory.get_stats()
        return jsonify(stats)

    @app.get("/")
    def index():
        return render_template("premium_dashboard.html")

    @app.get("/dashboard")
    def dashboard_page():
        return render_template("premium_dashboard.html")

    return app, socketio
