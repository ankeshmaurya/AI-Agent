from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel


@dataclass(frozen=True)
class OpenAIClientConfig:
    api_key: str
    model: str
    base_url: str = "https://api.groq.com/openai/v1"
    timeout_seconds: float = 30.0

    @classmethod
    def from_env(cls) -> "OpenAIClientConfig":
        api_key = os.getenv("OPENAI_API_KEY", "")
        model = os.getenv("OPENAI_MODEL", "llama-3.1-8b-instant")
        base_url = os.getenv("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
        timeout_seconds = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "30"))
        return cls(
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
        )


class OpenAIStructuredLLM:
    """OpenAI-compatible chat client that validates outputs against a Pydantic schema."""

    def __init__(self, config: OpenAIClientConfig) -> None:
        if not config.api_key:
            raise ValueError("OPENAI_API_KEY is required to initialize OpenAIStructuredLLM")

        self._config = config
        self._client = httpx.Client(timeout=config.timeout_seconds)

    def invoke_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[BaseModel],
        metadata: dict[str, Any] | None = None,
    ) -> BaseModel:
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=True)

        messages = [
            {
                "role": "system",
                "content": (
                    "You are a strict JSON generator. Return only JSON that satisfies this schema: "
                    f"{schema_json}"
                ),
            },
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        if metadata:
            messages.append(
                {
                    "role": "system",
                    "content": f"metadata={json.dumps(metadata, ensure_ascii=True)}",
                }
            )

        payload = {
            "model": self._config.model,
            "messages": messages,
            "temperature": 0,
        }

        response_format_mode = os.getenv("OPENAI_RESPONSE_FORMAT", "json_object").lower()
        if "groq.com" not in self._config.base_url and response_format_mode == "json_object":
            payload["response_format"] = {"type": "json_object"}

        response = self._client.post(
            f"{self._config.base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {self._config.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        )

        if response.status_code == 400 and "groq.com" in self._config.base_url:
            fallback_messages = [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": (
                        f"{user_prompt}\n\nReturn JSON that matches this schema: {schema_json}"
                    ),
                },
            ]
            fallback_payload = {
                "model": self._config.model,
                "messages": fallback_messages,
                "temperature": 0,
            }
            response = self._client.post(
                f"{self._config.base_url.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._config.api_key}",
                    "Content-Type": "application/json",
                },
                json=fallback_payload,
            )

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            detail = response.text
            raise httpx.HTTPStatusError(
                f"{exc} | response_body={detail[:400]}",
                request=exc.request,
                response=exc.response,
            )

        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        return schema.model_validate(parsed)

    def close(self) -> None:
        self._client.close()
