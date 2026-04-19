from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
import json
import os

import httpx

from app.tools.interfaces import (
    CustomerAdapter,
    CustomerLookupRequest,
    CustomerLookupResponse,
    KbAdapter,
    KbSearchRequest,
    KbSearchResponse,
    OrderLookupRequest,
    OrderLookupResponse,
    OrdersAdapter,
    RefundCreateRequest,
    RefundCreateResponse,
    RefundsAdapter,
    RefundCheckRequest,
    RefundCheckResponse,
    RiskAdapter,
    RiskAssessmentRequest,
    RiskAssessmentResponse,
)


@dataclass(frozen=True)
class HttpAdapterConfig:
    orders_base_url: str
    customers_base_url: str
    refunds_base_url: str
    kb_base_url: str
    risk_base_url: str
    service_token: str
    timeout_seconds: float = 8.0
    max_retries: int = 2


class _RetryingHttpClient:
    """Small retry wrapper to keep runtime deps minimal for hackathon build speed."""

    def __init__(self, timeout_seconds: float, max_retries: int) -> None:
        self._client = httpx.Client(timeout=timeout_seconds)
        self._max_retries = max_retries

    def request(self, method: str, url: str, *, headers: dict[str, str], json_body: dict[str, Any]) -> dict[str, Any]:
        attempts = 0
        while True:
            attempts += 1
            try:
                response = self._client.request(method=method, url=url, headers=headers, json=json_body)
                response.raise_for_status()
                return response.json()
            except httpx.HTTPError:
                if attempts > self._max_retries:
                    raise

    def close(self) -> None:
        self._client.close()


class _BaseServiceAdapter:
    def __init__(self, *, base_url: str, service_token: str, http_client: _RetryingHttpClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._service_token = service_token
        self._http = http_client

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        headers = {
            "X-Service-Token": self._service_token,
            "Content-Type": "application/json",
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers


class _LocalDataStore:
    def __init__(self, data_dir: Path) -> None:
        self._data_dir = data_dir
        self._customers = self._load_json("customers.json")
        self._orders = self._load_json("orders.json")
        self._products = self._load_json("products.json")
        self._tickets = self._load_json("tickets.json")

        self._customer_by_id = {c.get("customer_id"): c for c in self._customers}
        self._order_by_id = {o.get("order_id"): o for o in self._orders}
        self._orders_by_customer = {}
        for order in self._orders:
            customer_id = order.get("customer_id")
            self._orders_by_customer.setdefault(customer_id, []).append(order)

        self._product_by_id = {p.get("product_id"): p for p in self._products}

    def _load_json(self, filename: str) -> list[dict[str, Any]]:
        path = self._data_dir / filename
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)

    def get_customer(self, customer_id: str) -> dict[str, Any] | None:
        return self._customer_by_id.get(customer_id)

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        return self._order_by_id.get(order_id)

    def get_orders_for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        return self._orders_by_customer.get(customer_id, [])

    def get_product(self, product_id: str) -> dict[str, Any] | None:
        return self._product_by_id.get(product_id)

    def search_products(self, query: str) -> list[dict[str, Any]]:
        q = query.lower()
        hits = []
        for product in self._products:
            haystack = " ".join(
                str(product.get(field, ""))
                for field in ("name", "category", "notes")
            ).lower()
            if q in haystack:
                hits.append(product)
        return hits


class LocalOrdersAdapter(OrdersAdapter):
    def __init__(self, store: _LocalDataStore) -> None:
        self._store = store

    def lookup(self, request: OrderLookupRequest) -> OrderLookupResponse:
        order = None
        if request.order_id:
            order = self._store.get_order(request.order_id)
            if order and order.get("customer_id") != request.customer_id:
                order = None
        else:
            orders = self._store.get_orders_for_customer(request.customer_id)
            order = orders[0] if orders else None

        if not order:
            return OrderLookupResponse(found=False)

        return OrderLookupResponse(
            found=True,
            order_id=order.get("order_id"),
            status=order.get("status"),
            captured_amount=order.get("amount"),
            currency="USD",
            metadata=order,
        )


class LocalCustomerAdapter(CustomerAdapter):
    def __init__(self, store: _LocalDataStore) -> None:
        self._store = store

    def lookup(self, request: CustomerLookupRequest) -> CustomerLookupResponse:
        customer = self._store.get_customer(request.customer_id)
        if not customer:
            return CustomerLookupResponse(customer_id=request.customer_id, verification_status="not_found")

        tier = customer.get("tier", "standard")
        verification_status = "verified" if tier in {"vip", "premium"} else "standard"
        return CustomerLookupResponse(
            customer_id=customer.get("customer_id"),
            name=customer.get("name"),
            email=customer.get("email"),
            verification_status=verification_status,
            metadata=customer,
        )


class LocalRefundsAdapter(RefundsAdapter):
    def __init__(self, store: _LocalDataStore) -> None:
        self._store = store

    def create_refund(self, request: RefundCreateRequest) -> RefundCreateResponse:
        refund_id = f"rfnd-{uuid4().hex[:12]}"
        return RefundCreateResponse(
            refund_id=refund_id,
            status="submitted",
            metadata={
                "order_id": request.order_id,
                "customer_id": request.customer_id,
                "amount": request.amount,
                "currency": request.currency,
                "reason": request.reason,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )

    def check_refund(self, request: RefundCheckRequest) -> RefundCheckResponse:
        order = self._store.get_order(request.order_id)
        if not order or order.get("customer_id") != request.customer_id:
            return RefundCheckResponse(eligible=False, reason="order_not_found")

        if order.get("refund_status") == "refunded":
            return RefundCheckResponse(eligible=False, reason="already_refunded")

        customer = self._store.get_customer(request.customer_id) or {}
        customer_notes = str(customer.get("notes", "")).lower()
        is_vip_exception = "extended return" in customer_notes

        deadline = order.get("return_deadline")
        if deadline:
            deadline_dt = datetime.fromisoformat(deadline).date()
            if datetime.now(timezone.utc).date() > deadline_dt and not is_vip_exception:
                return RefundCheckResponse(
                    eligible=False,
                    reason="return_window_expired",
                    max_refundable_amount=order.get("amount"),
                    metadata=order,
                )

        return RefundCheckResponse(
            eligible=True,
            reason=None,
            max_refundable_amount=order.get("amount"),
            metadata=order,
        )


class LocalKbAdapter(KbAdapter):
    def __init__(self, store: _LocalDataStore) -> None:
        self._store = store

    def search(self, request: KbSearchRequest) -> KbSearchResponse:
        hits = self._store.search_products(request.query)
        response_hits = []
        for product in hits[: request.top_k]:
            excerpt = f"{product.get('name')} - {product.get('notes', '')}"
            response_hits.append(
                KbHit(
                    doc_id=product.get("product_id", "unknown"),
                    score=0.8,
                    excerpt=excerpt.strip(),
                    source_url=None,
                )
            )
        return KbSearchResponse(hits=response_hits)


class LocalRiskAdapter(RiskAdapter):
    def __init__(self, store: _LocalDataStore) -> None:
        self._store = store

    def assess(self, request: RiskAssessmentRequest) -> RiskAssessmentResponse:
        message = str(request.metadata.get("message", "")).lower()
        flags = []
        if any(word in message for word in ("lawyer", "chargeback", "dispute", "fraud", "scam")):
            flags.append("threat_language")

        customer = self._store.get_customer(request.customer_id) or {}
        tier = customer.get("tier", "standard")
        if tier == "standard" and request.intent == "refund":
            flags.append("standard_refund")

        risk_score = 0.2 if not flags else 0.75
        return RiskAssessmentResponse(
            risk_score=risk_score,
            risk_flags=flags,
            requires_human_approval=risk_score >= 0.7,
            allow_side_effects=risk_score < 0.7,
        )


class OrdersHttpAdapter(_BaseServiceAdapter, OrdersAdapter):
    def lookup(self, request: OrderLookupRequest) -> OrderLookupResponse:
        payload = self._http.request(
            "POST",
            f"{self._base_url}/internal/tools/orders/query",
            headers=self._headers(idempotency_key=f"order-lookup-{uuid4().hex}"),
            json_body=request.model_dump(exclude_none=True),
        )
        return OrderLookupResponse.model_validate(payload)


class CustomerHttpAdapter(_BaseServiceAdapter, CustomerAdapter):
    def lookup(self, request: CustomerLookupRequest) -> CustomerLookupResponse:
        payload = self._http.request(
            "POST",
            f"{self._base_url}/internal/tools/customers/get",
            headers=self._headers(idempotency_key=f"customer-lookup-{uuid4().hex}"),
            json_body=request.model_dump(exclude_none=True),
        )
        return CustomerLookupResponse.model_validate(payload)


class RefundsHttpAdapter(_BaseServiceAdapter, RefundsAdapter):
    def create_refund(self, request: RefundCreateRequest) -> RefundCreateResponse:
        idempotency_key = f"refund-{request.customer_id}-{request.order_id}-{uuid4().hex[:12]}"
        payload = self._http.request(
            "POST",
            f"{self._base_url}/internal/tools/refunds/create",
            headers=self._headers(idempotency_key=idempotency_key),
            json_body=request.model_dump(),
        )
        return RefundCreateResponse.model_validate(payload)

    def check_refund(self, request: RefundCheckRequest) -> RefundCheckResponse:
        payload = self._http.request(
            "POST",
            f"{self._base_url}/internal/tools/refunds/check",
            headers=self._headers(idempotency_key=f"refund-check-{uuid4().hex}"),
            json_body=request.model_dump(exclude_none=True),
        )
        return RefundCheckResponse.model_validate(payload)


class KbHttpAdapter(_BaseServiceAdapter, KbAdapter):
    def search(self, request: KbSearchRequest) -> KbSearchResponse:
        payload = self._http.request(
            "POST",
            f"{self._base_url}/internal/tools/kb/search",
            headers=self._headers(idempotency_key=f"kb-search-{uuid4().hex}"),
            json_body=request.model_dump(),
        )
        return KbSearchResponse.model_validate(payload)


class RiskHttpAdapter(_BaseServiceAdapter, RiskAdapter):
    def assess(self, request: RiskAssessmentRequest) -> RiskAssessmentResponse:
        payload = self._http.request(
            "POST",
            f"{self._base_url}/internal/risk/assess",
            headers=self._headers(idempotency_key=f"risk-assess-{uuid4().hex}"),
            json_body=request.model_dump(),
        )
        return RiskAssessmentResponse.model_validate(payload)


class AdapterBundle:
    def __init__(self, config: HttpAdapterConfig) -> None:
        use_local_data = os.getenv("USE_LOCAL_DATA", "false").lower() == "true"
        data_path = Path(os.getenv("LOCAL_DATA_PATH", ".")).resolve()
        if use_local_data:
            store = _LocalDataStore(data_path)
            self.orders = LocalOrdersAdapter(store)
            self.customers = LocalCustomerAdapter(store)
            self.refunds = LocalRefundsAdapter(store)
            self.kb = LocalKbAdapter(store)
            self.risk = LocalRiskAdapter(store)
            self._http = None
        else:
            http_client = _RetryingHttpClient(
                timeout_seconds=config.timeout_seconds,
                max_retries=config.max_retries,
            )
            self.orders = OrdersHttpAdapter(
                base_url=config.orders_base_url,
                service_token=config.service_token,
                http_client=http_client,
            )
            self.customers = CustomerHttpAdapter(
                base_url=config.customers_base_url,
                service_token=config.service_token,
                http_client=http_client,
            )
            self.refunds = RefundsHttpAdapter(
                base_url=config.refunds_base_url,
                service_token=config.service_token,
                http_client=http_client,
            )
            self.kb = KbHttpAdapter(
                base_url=config.kb_base_url,
                service_token=config.service_token,
                http_client=http_client,
            )
            self.risk = RiskHttpAdapter(
                base_url=config.risk_base_url,
                service_token=config.service_token,
                http_client=http_client,
            )

            self._http = http_client

    def close(self) -> None:
        if self._http is not None:
            self._http.close()
