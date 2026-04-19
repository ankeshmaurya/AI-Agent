from __future__ import annotations

from datetime import datetime, timezone

from app.graph.nodes import GraphDependencies
from app.graph.state import AgentGraphState, AuditState, Channel, TicketPriority, TicketState
from app.graph.workflow import build_support_graph
from app.llm.schemas import QAValidationOutput, QaDecision, ResolutionPlanOutput, RiskPolicyOutput, TicketCategoryOutput
from app.tools.interfaces import (
    KbSearchRequest,
    KbSearchResponse,
    OrderLookupRequest,
    OrderLookupResponse,
    RefundCreateRequest,
    RefundCreateResponse,
    RiskAssessmentRequest,
    RiskAssessmentResponse,
)


class FakeLLM:
    def __init__(self, *, qa_decisions: list[QaDecision], selected_tool: str = "refunds") -> None:
        self._qa_decisions = qa_decisions
        self._qa_index = 0
        self._selected_tool = selected_tool

    def invoke_structured(self, *, system_prompt, user_prompt, schema, metadata=None):
        if schema is TicketCategoryOutput:
            return TicketCategoryOutput(intent="refund", reasoning="duplicate charge", confidence=0.95)

        if schema is RiskPolicyOutput:
            return RiskPolicyOutput(
                risk_score=0.15,
                risk_flags=[],
                requires_human_approval=False,
                allow_side_effects=True,
                reasoning="low risk",
                confidence=0.92,
            )

        if schema is ResolutionPlanOutput:
            return ResolutionPlanOutput(
                plan="Validate order and create refund",
                customer_response="We have created your refund.",
                selected_tool=self._selected_tool,
                tool_input={
                    "order_id": "order_123",
                    "amount": 49.99,
                    "currency": "USD",
                    "reason": "duplicate_charge",
                },
                confidence=0.93,
            )

        if schema is QAValidationOutput:
            decision = self._qa_decisions[min(self._qa_index, len(self._qa_decisions) - 1)]
            self._qa_index += 1
            return QAValidationOutput(
                decision=decision,
                grounded=True,
                policy_compliant=True,
                tone_ok=True,
                completeness_score=0.94,
                feedback="",
                confidence=0.95,
            )

        raise AssertionError(f"Unexpected schema requested: {schema}")


class FakeOrders:
    def lookup(self, request: OrderLookupRequest) -> OrderLookupResponse:
        return OrderLookupResponse(
            found=True,
            order_id=request.order_id or "order_123",
            status="paid",
            captured_amount=49.99,
            currency="USD",
        )


class FakeRefunds:
    def create_refund(self, request: RefundCreateRequest) -> RefundCreateResponse:
        return RefundCreateResponse(refund_id="rf_001", status="created")


class FakeKb:
    def search(self, request: KbSearchRequest) -> KbSearchResponse:
        return KbSearchResponse(hits=[])


class FakeRisk:
    def __init__(self, *, requires_human: bool = False) -> None:
        self._requires_human = requires_human

    def assess(self, request: RiskAssessmentRequest) -> RiskAssessmentResponse:
        return RiskAssessmentResponse(
            risk_score=0.9 if self._requires_human else 0.2,
            risk_flags=["velocity"] if self._requires_human else [],
            requires_human_approval=self._requires_human,
            allow_side_effects=not self._requires_human,
        )


def _initial_state() -> AgentGraphState:
    return AgentGraphState(
        ticket=TicketState(
            ticket_id="tkt_001",
            customer_id="cust_001",
            channel=Channel.CHAT,
            message="I was charged twice. Please refund one charge.",
            created_at=datetime.now(timezone.utc),
            priority=TicketPriority.MEDIUM,
        ),
        audit=AuditState(trace_id="trc_001"),
    )


def test_happy_path_resolves_ticket() -> None:
    deps = GraphDependencies(
        llm=FakeLLM(qa_decisions=[QaDecision.APPROVE]),
        orders=FakeOrders(),
        refunds=FakeRefunds(),
        kb=FakeKb(),
        risk=FakeRisk(requires_human=False),
    )

    graph = build_support_graph(deps)
    result = AgentGraphState.model_validate(graph.invoke(_initial_state()))

    assert result.control.terminal_state is not None
    assert result.control.terminal_state.value == "resolved"
    assert result.outputs.final_response


def test_qa_revise_loops_back_then_approves() -> None:
    deps = GraphDependencies(
        llm=FakeLLM(qa_decisions=[QaDecision.REVISE, QaDecision.APPROVE]),
        orders=FakeOrders(),
        refunds=FakeRefunds(),
        kb=FakeKb(),
        risk=FakeRisk(requires_human=False),
    )

    state = _initial_state()
    state.control.max_retries = 3
    graph = build_support_graph(deps)
    result = AgentGraphState.model_validate(graph.invoke(state))

    assert result.control.terminal_state is not None
    assert result.control.terminal_state.value == "resolved"
    assert result.control.retries_used >= 1


def test_risk_escalation_path() -> None:
    deps = GraphDependencies(
        llm=FakeLLM(qa_decisions=[QaDecision.APPROVE]),
        orders=FakeOrders(),
        refunds=FakeRefunds(),
        kb=FakeKb(),
        risk=FakeRisk(requires_human=True),
    )

    graph = build_support_graph(deps)
    result = AgentGraphState.model_validate(graph.invoke(_initial_state()))

    assert result.control.terminal_state is not None
    assert result.control.terminal_state.value == "escalated"


def test_tool_failure_escalation_after_retry_limit() -> None:
    deps = GraphDependencies(
        llm=FakeLLM(qa_decisions=[QaDecision.APPROVE], selected_tool="unsupported_tool"),
        orders=FakeOrders(),
        refunds=FakeRefunds(),
        kb=FakeKb(),
        risk=FakeRisk(requires_human=False),
    )

    state = _initial_state()
    state.control.max_retries = 1

    graph = build_support_graph(deps)
    result = AgentGraphState.model_validate(graph.invoke(state))

    assert result.control.terminal_state is not None
    assert result.control.terminal_state.value == "escalated"
    assert result.tool_calls.calls
    assert result.tool_calls.calls[-1].status.value == "failed"
