from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel


class StructuredLLM(Protocol):
    """Interface for an LLM client that returns schema-validated objects."""

    def invoke_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel],
        metadata: dict[str, Any] | None = None,
    ) -> BaseModel:
        ...
