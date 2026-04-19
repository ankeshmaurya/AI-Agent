from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, Field


class OrderLookupRequest(BaseModel):
    customer_id: str
    order_id: str | None = None


class OrderLookupResponse(BaseModel):
    found: bool
    order_id: str | None = None
    status: str | None = None
    captured_amount: float | None = None
    currency: str | None = None
    metadata: dict = Field(default_factory=dict)


class RefundCreateRequest(BaseModel):
    customer_id: str
    order_id: str
    amount: float
    currency: str
    reason: str


class RefundCreateResponse(BaseModel):
    refund_id: str
    status: str
    metadata: dict = Field(default_factory=dict)


class RefundCheckRequest(BaseModel):
    customer_id: str
    order_id: str
    amount: float | None = None
    currency: str | None = None


class RefundCheckResponse(BaseModel):
    eligible: bool
    reason: str | None = None
    max_refundable_amount: float | None = None
    metadata: dict = Field(default_factory=dict)


class KbSearchRequest(BaseModel):
    query: str
    top_k: int = Field(default=5, ge=1, le=50)


class KbHit(BaseModel):
    doc_id: str
    score: float
    excerpt: str
    source_url: str | None = None


class KbSearchResponse(BaseModel):
    hits: list[KbHit] = Field(default_factory=list)


class CustomerLookupRequest(BaseModel):
    customer_id: str


class CustomerLookupResponse(BaseModel):
    customer_id: str
    name: str | None = None
    email: str | None = None
    verification_status: str | None = None
    metadata: dict = Field(default_factory=dict)


class RiskAssessmentRequest(BaseModel):
    ticket_id: str
    customer_id: str
    intent: str
    metadata: dict = Field(default_factory=dict)


class RiskAssessmentResponse(BaseModel):
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_flags: list[str] = Field(default_factory=list)
    requires_human_approval: bool = False
    allow_side_effects: bool = True


class GetOrderRequest(BaseModel):
    customer_id: str
    order_id: str | None = None


class GetOrderResponse(BaseModel):
    found: bool
    order_id: str | None = None
    status: str | None = None
    captured_amount: float | None = None
    currency: str | None = None
    metadata: dict = Field(default_factory=dict)


class GetCustomerRequest(BaseModel):
    customer_id: str


class GetCustomerResponse(BaseModel):
    customer_id: str
    name: str | None = None
    email: str | None = None
    verification_status: str | None = None
    metadata: dict = Field(default_factory=dict)


class CheckRefundRequest(BaseModel):
    customer_id: str
    order_id: str
    amount: float | None = None
    currency: str | None = None


class CheckRefundResponse(BaseModel):
    eligible: bool
    reason: str | None = None
    max_refundable_amount: float | None = None
    metadata: dict = Field(default_factory=dict)


class KnowledgeBaseSearchRequest(BaseModel):
    query: str
    top_k: int = Field(default=5, ge=1, le=50)


class KnowledgeBaseSearchHit(BaseModel):
    doc_id: str
    score: float
    excerpt: str
    source_url: str | None = None


class KnowledgeBaseSearchResponse(BaseModel):
    hits: list[KnowledgeBaseSearchHit] = Field(default_factory=list)


class OrdersAdapter(Protocol):
    def lookup(self, request: OrderLookupRequest) -> OrderLookupResponse:
        ...


class RefundsAdapter(Protocol):
    def create_refund(self, request: RefundCreateRequest) -> RefundCreateResponse:
        ...

    def check_refund(self, request: RefundCheckRequest) -> RefundCheckResponse:
        ...


class KbAdapter(Protocol):
    def search(self, request: KbSearchRequest) -> KbSearchResponse:
        ...


class CustomerAdapter(Protocol):
    def lookup(self, request: CustomerLookupRequest) -> CustomerLookupResponse:
        ...


class RiskAdapter(Protocol):
    def assess(self, request: RiskAssessmentRequest) -> RiskAssessmentResponse:
        ...


class PlannerToolExecutor(Protocol):
    def get_order(self, request: GetOrderRequest) -> GetOrderResponse:
        ...

    def get_customer(self, request: GetCustomerRequest) -> GetCustomerResponse:
        ...

    def check_refund(self, request: CheckRefundRequest) -> CheckRefundResponse:
        ...

    def knowledge_base_search(self, request: KnowledgeBaseSearchRequest) -> KnowledgeBaseSearchResponse:
        ...
