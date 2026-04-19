from __future__ import annotations

import json

from app.agents.planner import PlannerContext, PlannerDecision, ToolName, ToolRegistryExecutor, ToolUsingPlanner


class FakeLLM:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def chat_with_tools(self, *, system_prompt: str, user_prompt: str, tools: list[dict]):
        return self.payload


def test_planner_executes_tool_call_and_wraps_output() -> None:
    payload = {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "get_order",
                                "arguments": json.dumps({"customer_id": "cust_1", "order_id": "ord_9"}),
                            }
                        }
                    ]
                }
            }
        ]
    }

    def get_order(args):
        return {"order_id": args["order_id"], "status": "paid"}

    executor = ToolRegistryExecutor(
        get_order=get_order,
        get_customer=lambda args: {},
        check_refund=lambda args: {},
        knowledge_base_search=lambda args: {},
    )
    planner = ToolUsingPlanner(FakeLLM(payload), executor)

    result = planner.plan(PlannerContext(ticket_id="t1", customer_id="cust_1", message="Where is my order?"))

    assert result.tool_name == ToolName.GET_ORDER
    assert result.tool_args["order_id"] == "ord_9"
    assert "paid" in result.final_answer


def test_planner_parses_structured_json_answer_without_tool_call() -> None:
    payload = {
        "choices": [
            {
                "message": {
                    "content": PlannerDecision(
                        tool_name=None,
                        tool_args={},
                        final_answer="Please wait 24 hours.",
                        confidence=0.88,
                        reasoning="KB answer is enough.",
                    ).model_dump_json()
                }
            }
        ]
    }

    executor = ToolRegistryExecutor(
        get_order=lambda args: {},
        get_customer=lambda args: {},
        check_refund=lambda args: {},
        knowledge_base_search=lambda args: {},
    )
    planner = ToolUsingPlanner(FakeLLM(payload), executor)

    result = planner.plan(PlannerContext(ticket_id="t2", customer_id="cust_2", message="How long does shipping take?"))

    assert result.tool_name is None
    assert result.final_answer == "Please wait 24 hours."
    assert result.confidence == 0.88
