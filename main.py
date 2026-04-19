from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel

from app.agents.planner import ConcreteToolExecutor, OpenAIPlannerClient, ToolUsingPlanner
from app.api.server import create_app
from app.graph.nodes import GraphDependencies
from app.llm.openai_client import OpenAIClientConfig, OpenAIStructuredLLM
from app.memory import MemoryStore, MemoryAugmentedResolver
from app.tools.http_adapters import AdapterBundle, HttpAdapterConfig
from app.tools.interfaces import (
    CustomerLookupRequest,
    KbSearchRequest,
    OrderLookupRequest,
    RefundCheckRequest,
)


class DemoStructuredLLM:
    """Replace with provider-specific implementation (OpenAI/Azure/etc)."""

    def invoke_structured(self, *, system_prompt: str, user_prompt: str, schema: type[BaseModel], metadata=None):
        raise NotImplementedError("Wire your real LLM client here")


def load_env_file(path: str = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def build_dependencies() -> GraphDependencies:
    load_env_file()
    llm = OpenAIStructuredLLM(OpenAIClientConfig.from_env())

    cfg = HttpAdapterConfig(
        orders_base_url=os.getenv("ORDERS_BASE_URL", "http://localhost:8000"),
        customers_base_url=os.getenv("CUSTOMERS_BASE_URL", "http://localhost:8000"),
        refunds_base_url=os.getenv("REFUNDS_BASE_URL", "http://localhost:8000"),
        kb_base_url=os.getenv("KB_BASE_URL", "http://localhost:8000"),
        risk_base_url=os.getenv("RISK_BASE_URL", "http://localhost:8000"),
        service_token=os.getenv("SERVICE_TOKEN", "change-me"),
        timeout_seconds=float(os.getenv("HTTP_TIMEOUT_SECONDS", "8")),
        max_retries=int(os.getenv("HTTP_MAX_RETRIES", "2")),
    )

    adapters = AdapterBundle(cfg)
    return GraphDependencies(
        llm=llm,
        orders=adapters.orders,
        refunds=adapters.refunds,
        kb=adapters.kb,
        risk=adapters.risk,
    )


def build_planner(adapters: AdapterBundle) -> ToolUsingPlanner:
    load_env_file()
    planner_client = OpenAIPlannerClient(
        api_key=os.getenv("OPENAI_API_KEY", ""),
        model=os.getenv("OPENAI_MODEL", "llama-3.1-8b-instant"),
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.groq.com/openai/v1"),
        timeout=float(os.getenv("OPENAI_TIMEOUT_SECONDS", "30")),
    )
    planner_executor = ConcreteToolExecutor(
        get_order=lambda args: adapters.orders.lookup(OrderLookupRequest.model_validate(args)),
        get_customer=lambda args: adapters.customers.lookup(CustomerLookupRequest.model_validate(args)),
        check_refund=lambda args: adapters.refunds.check_refund(RefundCheckRequest.model_validate(args)),
        knowledge_base_search=lambda args: adapters.kb.search(KbSearchRequest.model_validate(args)),
    )
    return ToolUsingPlanner(planner_client, planner_executor)


def build_memory() -> tuple[MemoryStore, MemoryAugmentedResolver]:
    """Initialize cross-ticket memory system."""
    memory_path = Path("data/ticket_memory.jsonl")
    memory = MemoryStore(storage_path=memory_path)
    memory_resolver = MemoryAugmentedResolver(memory)
    return memory, memory_resolver


def run() -> None:
    load_env_file()
    llm = OpenAIStructuredLLM(OpenAIClientConfig.from_env())

    cfg = HttpAdapterConfig(
        orders_base_url=os.getenv("ORDERS_BASE_URL", "http://localhost:8000"),
        customers_base_url=os.getenv("CUSTOMERS_BASE_URL", "http://localhost:8000"),
        refunds_base_url=os.getenv("REFUNDS_BASE_URL", "http://localhost:8000"),
        kb_base_url=os.getenv("KB_BASE_URL", "http://localhost:8000"),
        risk_base_url=os.getenv("RISK_BASE_URL", "http://localhost:8000"),
        service_token=os.getenv("SERVICE_TOKEN", "change-me"),
        timeout_seconds=float(os.getenv("HTTP_TIMEOUT_SECONDS", "8")),
        max_retries=int(os.getenv("HTTP_MAX_RETRIES", "2")),
    )
    adapters = AdapterBundle(cfg)
    deps = GraphDependencies(
        llm=llm,
        orders=adapters.orders,
        refunds=adapters.refunds,
        kb=adapters.kb,
        risk=adapters.risk,
    )
    enable_planner = os.getenv("ENABLE_PLANNER", "false").lower() == "true"
    planner = build_planner(adapters) if enable_planner else None
    memory, memory_resolver = build_memory()
    app, socketio = create_app(deps, planner, memory, memory_resolver)
    socketio.run(app, host="0.0.0.0", port=5000, debug=True)


if __name__ == "__main__":
    run()
