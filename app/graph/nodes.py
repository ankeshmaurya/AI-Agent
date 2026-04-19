from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from app.graph.state import AgentGraphState, TerminalState, ToolCall, ToolCallStatus
from app.llm.interfaces import StructuredLLM
from app.llm.schemas import QAValidationOutput, ResolutionPlanOutput, RiskPolicyOutput, TicketCategoryOutput
from app.tools.interfaces import (
    KbSearchRequest,
    OrderLookupRequest,
    RefundCreateRequest,
    RiskAssessmentRequest,
    KbAdapter,
    OrdersAdapter,
    RefundsAdapter,
    RiskAdapter,
)


@dataclass(frozen=True)
class GraphDependencies:
    llm: StructuredLLM
    orders: OrdersAdapter
    refunds: RefundsAdapter
    kb: KbAdapter
    risk: RiskAdapter


def _sync_overall_confidence(state: AgentGraphState) -> None:
    values = [
        state.classifier.confidence,
        state.resolver.resolver_confidence,
        state.risk.risk_score,
        state.qa.completeness_score,
    ]
    # Keep a single scalar snapshot in audit metadata for dashboard rendering.
    state.audit.model_versions["overall_confidence"] = f"{sum(values) / len(values):.4f}"


def classifier_node(state: AgentGraphState, deps: GraphDependencies) -> AgentGraphState:
    state.control.current_node = "classifier"

    result = deps.llm.invoke_structured(
        system_prompt=(
            "Classify the support ticket intent. Return one of: order_status, refund, return, "
            "technical_issue, unknown with calibrated confidence."
        ),
        user_prompt=state.ticket.message,
        schema=TicketCategoryOutput,
        metadata={"trace_id": state.audit.trace_id, "ticket_id": state.ticket.ticket_id},
    )
    parsed = TicketCategoryOutput.model_validate(result)

    state.classifier.intent = parsed.intent
    state.classifier.routing_label = parsed.intent.value
    state.classifier.required_tools = {
        "order_status": ["orders"],
        "refund": ["orders", "refunds"],
        "return": ["orders", "kb"],
        "technical_issue": ["kb"],
        "unknown": ["kb"],
    }[parsed.intent.value]
    state.classifier.confidence = parsed.confidence

    # Persist reasoning summary in resolver plan context for downstream explainability.
    state.resolver.plan = parsed.reasoning
    _sync_overall_confidence(state)
    return state


def risk_node(state: AgentGraphState, deps: GraphDependencies) -> AgentGraphState:
    state.control.current_node = "risk"

    tool_assessment = deps.risk.assess(
        RiskAssessmentRequest(
            ticket_id=state.ticket.ticket_id,
            customer_id=state.ticket.customer_id,
            intent=state.classifier.intent.value,
            metadata={
                "channel": state.ticket.channel.value,
                **state.resolver.tool_input,
            },
        )
    )

    llm_risk = deps.llm.invoke_structured(
        system_prompt=(
            "Given policy engine output, return normalized risk summary with confidence and "
            "human-approval decision."
        ),
        user_prompt=tool_assessment.model_dump_json(),
        schema=RiskPolicyOutput,
        metadata={"trace_id": state.audit.trace_id, "ticket_id": state.ticket.ticket_id},
    )
    parsed = RiskPolicyOutput.model_validate(llm_risk)

    state.risk.risk_score = parsed.risk_score
    state.risk.policy_flags = parsed.risk_flags or tool_assessment.risk_flags
    state.risk.requires_human_approval = parsed.requires_human_approval or tool_assessment.requires_human_approval
    state.risk.allow_side_effects = parsed.allow_side_effects and tool_assessment.allow_side_effects
    state.risk.reason = parsed.reasoning

    _sync_overall_confidence(state)
    return state


def resolver_node(state: AgentGraphState, deps: GraphDependencies) -> AgentGraphState:
    state.control.current_node = "resolver"

    resolution = deps.llm.invoke_structured(
        system_prompt=(
            "Create a deterministic resolution plan. If tool call is required, include selected_tool "
            "and exact tool_input payload."
        ),
        user_prompt=(
            f"intent={state.classifier.intent.value}; message={state.ticket.message}; "
            f"risk={state.risk.risk_score}; flags={state.risk.policy_flags}"
        ),
        schema=ResolutionPlanOutput,
        metadata={"trace_id": state.audit.trace_id, "ticket_id": state.ticket.ticket_id},
    )
    parsed = ResolutionPlanOutput.model_validate(resolution)

    state.resolver.plan = parsed.plan
    state.resolver.draft_response = parsed.customer_response
    state.resolver.selected_tool = parsed.selected_tool
    state.resolver.tool_input = parsed.tool_input
    state.resolver.resolver_confidence = parsed.confidence

    if not state.resolver.selected_tool:
        _sync_overall_confidence(state)
        return state

    selected = state.resolver.selected_tool
    started_at = datetime.now(timezone.utc)
    response_payload: dict = {}
    status = ToolCallStatus.COMPLETED

    try:
        if selected == "orders":
            order_resp = deps.orders.lookup(
                OrderLookupRequest(
                    customer_id=state.ticket.customer_id,
                    order_id=state.resolver.tool_input.get("order_id"),
                )
            )
            response_payload = order_resp.model_dump()

        elif selected == "refunds":
            refund_resp = deps.refunds.create_refund(
                RefundCreateRequest(
                    customer_id=state.ticket.customer_id,
                    order_id=state.resolver.tool_input["order_id"],
                    amount=float(state.resolver.tool_input["amount"]),
                    currency=state.resolver.tool_input["currency"],
                    reason=state.resolver.tool_input.get("reason", "customer_request"),
                )
            )
            response_payload = refund_resp.model_dump()

        elif selected == "kb":
            kb_resp = deps.kb.search(
                KbSearchRequest(
                    query=state.resolver.tool_input.get("query", state.ticket.message),
                    top_k=int(state.resolver.tool_input.get("top_k", state.rag.top_k)),
                )
            )
            response_payload = kb_resp.model_dump()
            state.rag.query = state.resolver.tool_input.get("query", state.ticket.message)
            state.rag.retrieved_docs = [hit.doc_id for hit in kb_resp.hits]
            state.rag.citations = [hit.source_url for hit in kb_resp.hits if hit.source_url]

        else:
            raise ValueError(f"Unsupported tool selected by resolver: {selected}")

    except Exception as exc:
        status = ToolCallStatus.FAILED
        response_payload = {"error": str(exc)}
        state.control.retries_used += 1

    call = ToolCall(
        call_id=f"call_{uuid4().hex[:12]}",
        tool_name=selected,
        request=state.resolver.tool_input,
        response=response_payload,
        status=status,
        started_at=started_at,
        ended_at=datetime.now(timezone.utc),
        idempotency_key=f"{state.ticket.ticket_id}:{selected}:{uuid4().hex[:8]}",
    )
    state.record_tool_call(call)

    if status == ToolCallStatus.COMPLETED:
        state.outputs.final_response = state.resolver.draft_response
    else:
        state.outputs.internal_notes = response_payload.get("error", "tool_call_failed")

    _sync_overall_confidence(state)
    return state


def qa_node(state: AgentGraphState, deps: GraphDependencies) -> AgentGraphState:
    state.control.current_node = "qa"

    qa = deps.llm.invoke_structured(
        system_prompt=(
            "Validate whether resolution is grounded, policy compliant, and complete. "
            "Return decision: approve, revise, escalate."
        ),
        user_prompt=(
            f"resolution={state.outputs.final_response}; tool_calls={len(state.tool_calls.calls)}; "
            f"risk_flags={state.risk.policy_flags}; allow_side_effects={state.risk.allow_side_effects}"
        ),
        schema=QAValidationOutput,
        metadata={"trace_id": state.audit.trace_id, "ticket_id": state.ticket.ticket_id},
    )
    parsed = QAValidationOutput.model_validate(qa)

    state.qa.grounded = parsed.grounded
    state.qa.policy_compliant = parsed.policy_compliant
    state.qa.tone_ok = parsed.tone_ok
    state.qa.completeness_score = parsed.completeness_score
    state.qa.qa_decision = parsed.decision
    state.qa.feedback = parsed.feedback

    if parsed.decision.value == "approve":
        state.set_terminal(TerminalState.RESOLVED)
    elif parsed.decision.value == "escalate":
        state.set_terminal(TerminalState.ESCALATED)
        state.outputs.escalation_payload = {
            "reason": parsed.feedback or "qa_escalation",
            "ticket_id": state.ticket.ticket_id,
        }
    else:
        state.control.retries_used += 1

    _sync_overall_confidence(state)
    return state


def escalate_node(state: AgentGraphState) -> AgentGraphState:
    state.control.current_node = "escalate"
    state.set_terminal(TerminalState.ESCALATED)
    if not state.outputs.escalation_payload:
        state.outputs.escalation_payload = {
            "reason": state.risk.reason or "manual_review_required",
            "ticket_id": state.ticket.ticket_id,
        }
    return state
