from __future__ import annotations

import httpx

from app.tools.http_adapters import (
    KbHttpAdapter,
    OrdersHttpAdapter,
    RefundsHttpAdapter,
    RiskHttpAdapter,
    _RetryingHttpClient,
)
from app.tools.interfaces import KbSearchRequest, OrderLookupRequest, RefundCreateRequest, RiskAssessmentRequest


class StubHttp:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def request(self, method, url, *, headers, json_body):
        self.calls.append(
            {
                "method": method,
                "url": url,
                "headers": headers,
                "json_body": json_body,
            }
        )
        return self.payload


def test_orders_adapter_sets_headers_and_endpoint() -> None:
    stub = StubHttp({"found": True, "order_id": "o1", "status": "paid", "captured_amount": 10.0, "currency": "USD"})
    adapter = OrdersHttpAdapter(base_url="http://svc", service_token="abc", http_client=stub)

    result = adapter.lookup(OrderLookupRequest(customer_id="c1", order_id="o1"))

    assert result.order_id == "o1"
    assert stub.calls
    call = stub.calls[0]
    assert call["url"].endswith("/internal/tools/orders/query")
    assert call["headers"]["X-Service-Token"] == "abc"
    assert "Idempotency-Key" in call["headers"]


def test_refunds_adapter_sets_headers_and_endpoint() -> None:
    stub = StubHttp({"refund_id": "r1", "status": "created"})
    adapter = RefundsHttpAdapter(base_url="http://svc", service_token="abc", http_client=stub)

    result = adapter.create_refund(
        RefundCreateRequest(customer_id="c1", order_id="o1", amount=10.0, currency="USD", reason="dup")
    )

    assert result.refund_id == "r1"
    call = stub.calls[0]
    assert call["url"].endswith("/internal/tools/refunds/create")
    assert call["headers"]["X-Service-Token"] == "abc"
    assert "Idempotency-Key" in call["headers"]


def test_kb_adapter_sets_headers_and_endpoint() -> None:
    stub = StubHttp({"hits": []})
    adapter = KbHttpAdapter(base_url="http://svc", service_token="abc", http_client=stub)

    result = adapter.search(KbSearchRequest(query="refund policy", top_k=3))

    assert result.hits == []
    call = stub.calls[0]
    assert call["url"].endswith("/internal/tools/kb/search")
    assert call["headers"]["X-Service-Token"] == "abc"
    assert "Idempotency-Key" in call["headers"]


def test_risk_adapter_sets_headers_and_endpoint() -> None:
    stub = StubHttp(
        {"risk_score": 0.1, "risk_flags": [], "requires_human_approval": False, "allow_side_effects": True}
    )
    adapter = RiskHttpAdapter(base_url="http://svc", service_token="abc", http_client=stub)

    result = adapter.assess(RiskAssessmentRequest(ticket_id="t1", customer_id="c1", intent="refund", metadata={}))

    assert result.requires_human_approval is False
    call = stub.calls[0]
    assert call["url"].endswith("/internal/risk/assess")
    assert call["headers"]["X-Service-Token"] == "abc"
    assert "Idempotency-Key" in call["headers"]


def test_retrying_http_client_retries_then_succeeds() -> None:
    client = _RetryingHttpClient(timeout_seconds=5, max_retries=2)

    attempts = {"n": 0}

    class DummyResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"ok": True}

    def flaky_request(*args, **kwargs):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ConnectError("boom")
        return DummyResponse()

    client._client.request = flaky_request

    payload = client.request(
        "POST",
        "http://svc/endpoint",
        headers={"X-Service-Token": "abc"},
        json_body={"k": "v"},
    )

    assert payload == {"ok": True}
    assert attempts["n"] == 2
