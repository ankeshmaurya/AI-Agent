from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Protocol

import httpx
from pydantic import BaseModel, Field


class ToolName(str, Enum):
    GET_ORDER = "get_order"
    GET_CUSTOMER = "get_customer"
    CHECK_REFUND = "check_refund"
    KNOWLEDGE_BASE_SEARCH = "knowledge_base_search"


class PlannerDecision(BaseModel):
    tool_name: ToolName | None = None
    tool_args: dict[str, Any] = Field(default_factory=dict)
    final_answer: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reasoning: str = ""


class ToolResult(BaseModel):
    tool_name: ToolName
    args: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)


class ToolExecutor(Protocol):
    def execute(self, tool_name: ToolName, args: dict[str, Any]) -> dict[str, Any]:
        ...
from app.tools.interfaces import (
    CheckRefundRequest,
    CheckRefundResponse,
    GetCustomerRequest,
    GetCustomerResponse,
    GetOrderRequest,
    GetOrderResponse,
    KnowledgeBaseSearchRequest,
    KnowledgeBaseSearchResponse,
)


class OpenAIPlannerClient:
    """Tool-calling LLM client with structured JSON fallback.

    The model is free to choose a tool via function calling, and we still
    require the final planner output to validate against PlannerDecision.
    """

    def __init__(self, api_key: str, model: str, base_url: str = "https://api.openai.com/v1", timeout: float = 30.0) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout)

    def chat_with_tools(self, *, system_prompt: str, user_prompt: str, tools: list[dict[str, Any]]) -> dict[str, Any]:
        response = self._client.post(
            f"{self._base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
            json={
                "model": self._model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "tools": tools,
                "tool_choice": "auto",
                "temperature": 0,
                "response_format": {"type": "json_object"},
            },
        )
        response.raise_for_status()
        return response.json()

    def close(self) -> None:
        self._client.close()


@dataclass(frozen=True)
class PlannerContext:
    ticket_id: str
    customer_id: str
    message: str
    metadata: dict[str, Any] | None = None


class ToolUsingPlanner:
    def __init__(self, llm: OpenAIPlannerClient, executor: ToolExecutor) -> None:
        self._llm = llm
        self._executor = executor

    @staticmethod
    def tool_specs() -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": ToolName.GET_ORDER.value,
                    "description": "Fetch order details for a customer. Use when you need order state, charges, shipments, or order identifiers.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "customer_id": {"type": "string"},
                            "order_id": {"type": "string"},
                        },
                        "required": ["customer_id"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": ToolName.GET_CUSTOMER.value,
                    "description": "Fetch customer profile, account state, and verification flags.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "customer_id": {"type": "string"},
                        },
                        "required": ["customer_id"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": ToolName.CHECK_REFUND.value,
                    "description": "Check refund eligibility, prior refund status, and refund limits.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "customer_id": {"type": "string"},
                            "order_id": {"type": "string"},
                            "amount": {"type": "number"},
                            "currency": {"type": "string"},
                        },
                        "required": ["customer_id", "order_id"],
                        "additionalProperties": False,
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": ToolName.KNOWLEDGE_BASE_SEARCH.value,
                    "description": "Search the knowledge base for policy, troubleshooting, or support articles.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "top_k": {"type": "integer", "minimum": 1, "maximum": 10},
                        },
                        "required": ["query"],
                        "additionalProperties": False,
                    },
                },
            },
        ]

    def plan(self, context: PlannerContext) -> PlannerDecision:
        system_prompt = (
            "You are a support-planning agent. Decide whether to call tools and what final answer to produce. "
            "Choose only from the provided tools, and return a single JSON object matching the planner schema. "
            "If a tool is needed, include tool_name and tool_args. If no tool is needed, provide final_answer. "
            "Do not invent tool outputs. Keep confidence calibrated."
        )

        user_prompt = json.dumps(
            {
                "ticket_id": context.ticket_id,
                "customer_id": context.customer_id,
                "message": context.message,
                "metadata": context.metadata or {},
            },
            ensure_ascii=True,
        )

        payload = self._llm.chat_with_tools(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            tools=self.tool_specs(),
        )

        choices = payload.get("choices", [])
        if not choices:
            raise ValueError("LLM response did not contain choices")

        message = choices[0]["message"]
        tool_calls = message.get("tool_calls", [])
        if tool_calls:
            tool_call = tool_calls[0]
            tool_name = ToolName(tool_call["function"]["name"])
            tool_args = json.loads(tool_call["function"].get("arguments", "{}"))
            output = self._executor.execute(tool_name, tool_args)
            return PlannerDecision(
                tool_name=tool_name,
                tool_args=tool_args,
                final_answer=json.dumps(output, ensure_ascii=True),
                confidence=0.0,
                reasoning="LLM chose a tool call and executor returned tool output.",
            )

        content = message.get("content", "{}")
        return PlannerDecision.model_validate_json(content)


class ToolRegistryExecutor:
    def __init__(
        self,
        *,
        get_order: Any,
        get_customer: Any,
        check_refund: Any,
        knowledge_base_search: Any,
    ) -> None:
        self._tools = {
            ToolName.GET_ORDER: get_order,
            ToolName.GET_CUSTOMER: get_customer,
            ToolName.CHECK_REFUND: check_refund,
            ToolName.KNOWLEDGE_BASE_SEARCH: knowledge_base_search,
        }

    def execute(self, tool_name: ToolName, args: dict[str, Any]) -> dict[str, Any]:
        tool = self._tools[tool_name]
        return tool(args)


def planner_prompt_design() -> dict[str, str]:
    return {
        "system": (
            "You are a reasoning planner for customer support. First decide if you need a tool. "
            "Use get_order for order lookup, get_customer for customer profile or verification, "
            "check_refund for refund eligibility, and knowledge_base_search for policy or troubleshooting. "
            "Return only JSON with confidence, reasoning, and either tool_name/tool_args or final_answer."
        ),
        "output_schema": PlannerDecision.model_json_schema(mode="serialization"),
    }


def example_tool_call_flow() -> dict[str, Any]:
    return {
        "ticket": {
            "customer_id": "cust_123",
            "message": "I was charged twice and need a refund.",
        },
        "planner": [
            "LLM inspects ticket and chooses check_refund.",
            "Executor runs check_refund with customer_id and order_id.",
            "LLM consumes tool output and produces final structured JSON response.",
        ],
    }


class ConcreteToolExecutor:
    def __init__(
        self,
        *,
        get_order: Any,
        get_customer: Any,
        check_refund: Any,
        knowledge_base_search: Any,
    ) -> None:
        self._get_order = get_order
        self._get_customer = get_customer
        self._check_refund = check_refund
        self._knowledge_base_search = knowledge_base_search

    def get_order(self, request: GetOrderRequest) -> GetOrderResponse:
        return GetOrderResponse.model_validate(self._get_order(request.model_dump()))

    def get_customer(self, request: GetCustomerRequest) -> GetCustomerResponse:
        return GetCustomerResponse.model_validate(self._get_customer(request.model_dump()))

    def check_refund(self, request: CheckRefundRequest) -> CheckRefundResponse:
        return CheckRefundResponse.model_validate(self._check_refund(request.model_dump()))

    def knowledge_base_search(self, request: KnowledgeBaseSearchRequest) -> KnowledgeBaseSearchResponse:
        return KnowledgeBaseSearchResponse.model_validate(self._knowledge_base_search(request.model_dump()))

    def execute(self, tool_name: ToolName, args: dict[str, Any]) -> dict[str, Any]:
        if tool_name == ToolName.GET_ORDER:
            return self.get_order(GetOrderRequest.model_validate(args)).model_dump()
        if tool_name == ToolName.GET_CUSTOMER:
            return self.get_customer(GetCustomerRequest.model_validate(args)).model_dump()
        if tool_name == ToolName.CHECK_REFUND:
            return self.check_refund(CheckRefundRequest.model_validate(args)).model_dump()
        if tool_name == ToolName.KNOWLEDGE_BASE_SEARCH:
            return self.knowledge_base_search(KnowledgeBaseSearchRequest.model_validate(args)).model_dump()
        raise ValueError(f"Unsupported tool: {tool_name}")
