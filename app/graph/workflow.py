from __future__ import annotations

from langgraph.graph import END, StateGraph

from app.graph.nodes import GraphDependencies, classifier_node, escalate_node, qa_node, resolver_node, risk_node
from app.graph.state import AgentGraphState


def _route_after_risk(state: AgentGraphState) -> str:
    if state.risk.requires_human_approval:
        return "escalate"
    return "resolver"


def _route_after_resolver(state: AgentGraphState) -> str:
    if not state.tool_calls.calls:
        return "qa"

    last_call = state.tool_calls.calls[-1]
    if last_call.status.value == "failed" and state.control.retries_used >= state.control.max_retries:
        return "escalate"

    return "qa"


def _route_after_qa(state: AgentGraphState) -> str:
    if state.control.terminal_state is not None:
        return "done"

    if state.qa.qa_decision.value == "revise" and state.control.retries_used < state.control.max_retries:
        return "resolver"

    return "escalate"


def build_support_graph(deps: GraphDependencies):
    graph = StateGraph(AgentGraphState)

    graph.add_node("classifier", lambda s: classifier_node(s, deps))
    graph.add_node("risk", lambda s: risk_node(s, deps))
    graph.add_node("resolver", lambda s: resolver_node(s, deps))
    graph.add_node("qa", lambda s: qa_node(s, deps))
    graph.add_node("escalate", escalate_node)

    graph.set_entry_point("classifier")
    graph.add_edge("classifier", "risk")

    graph.add_conditional_edges(
        "risk",
        _route_after_risk,
        {
            "resolver": "resolver",
            "escalate": "escalate",
        },
    )

    graph.add_conditional_edges(
        "resolver",
        _route_after_resolver,
        {
            "qa": "qa",
            "escalate": "escalate",
        },
    )

    graph.add_conditional_edges(
        "qa",
        _route_after_qa,
        {
            "resolver": "resolver",
            "escalate": "escalate",
            "done": END,
        },
    )

    graph.add_edge("escalate", END)
    return graph.compile()
