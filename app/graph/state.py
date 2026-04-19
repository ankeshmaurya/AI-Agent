from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class Channel(str, Enum):
    EMAIL = "email"
    CHAT = "chat"
    VOICE = "voice"
    WEB = "web"


class TicketPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class Intent(str, Enum):
    ORDER_STATUS = "order_status"
    REFUND = "refund"
    RETURN = "return"
    TECHNICAL_ISSUE = "technical_issue"
    UNKNOWN = "unknown"


class QaDecision(str, Enum):
    APPROVE = "approve"
    REVISE = "revise"
    ESCALATE = "escalate"


class ToolCallStatus(str, Enum):
    STARTED = "started"
    COMPLETED = "completed"
    FAILED = "failed"


class TerminalState(str, Enum):
    RESOLVED = "resolved"
    ESCALATED = "escalated"
    FAILED = "failed"


class RoleMessage(BaseModel):
    role: str = Field(description="system|user|assistant|tool")
    content: str


class TicketState(BaseModel):
    ticket_id: str
    customer_id: str
    channel: Channel
    message: str
    created_at: datetime
    priority: TicketPriority
    
    # Context fields for memory retrieval
    customer_tier: str = "standard"
    product_category: str = ""
    return_window_expired: bool = False
    warranty_active: bool = False


class ContextState(BaseModel):
    conversation_history: list[RoleMessage] = Field(default_factory=list)
    attachments: list[str] = Field(default_factory=list)
    locale: str = "en-US"


class ClassifierState(BaseModel):
    intent: Intent = Intent.UNKNOWN
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    required_tools: list[str] = Field(default_factory=list)
    routing_label: str = "default"


class RiskState(BaseModel):
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    policy_flags: list[str] = Field(default_factory=list)
    requires_human_approval: bool = False
    allow_side_effects: bool = True
    reason: str = ""
    threat_level: str = "low"  # low, medium, high


class ResolverState(BaseModel):
    plan: str = ""
    draft_response: str = ""
    selected_tool: str | None = None
    tool_input: dict[str, Any] = Field(default_factory=dict)
    resolver_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    memory_boosted_confidence: float = Field(default=0.0, ge=0.0, le=1.0)  # After memory adjustment


class QAState(BaseModel):
    grounded: bool = False
    policy_compliant: bool = False
    tone_ok: bool = False
    completeness_score: float = Field(default=0.0, ge=0.0, le=1.0)
    qa_decision: QaDecision = QaDecision.REVISE
    feedback: str = ""
    approved: bool = False  # True if QA decision is APPROVE


class ToolCall(BaseModel):
    call_id: str
    tool_name: str
    request: dict[str, Any] = Field(default_factory=dict)
    response: dict[str, Any] = Field(default_factory=dict)
    status: ToolCallStatus = ToolCallStatus.STARTED
    started_at: datetime
    ended_at: datetime | None = None
    idempotency_key: str


class ToolCallsState(BaseModel):
    calls: list[ToolCall] = Field(default_factory=list)


class RAGState(BaseModel):
    query: str = ""
    retrieved_docs: list[str] = Field(default_factory=list)
    citations: list[str] = Field(default_factory=list)
    retrieval_latency_ms: int = 0
    top_k: int = 5


class MemoryState(BaseModel):
    customer_summary: str = ""
    prior_resolutions: list[str] = Field(default_factory=list)
    known_preferences: list[str] = Field(default_factory=list)
    unresolved_patterns: list[str] = Field(default_factory=list)
    last_updated_at: datetime | None = None
    
    # Cross-ticket memory fields
    similar_cases: list[dict[str, Any]] = Field(default_factory=list)  # From MemoryRetrievalResult
    confidence_adjustment: float = Field(default=0.0, ge=-0.2, le=0.2)
    precedent_found: bool = False
    memory_recommendation: str = ""
    boost_applied: bool = False


class OutputsState(BaseModel):
    final_response: str = ""
    internal_notes: str = ""
    escalation_payload: dict[str, Any] = Field(default_factory=dict)
    response_channel_payload: dict[str, Any] = Field(default_factory=dict)


class ControlState(BaseModel):
    current_node: str = "ingest_ticket"
    next_node: str | None = None
    retries_used: int = 0
    max_retries: int = 2
    paused_for_approval: bool = False
    terminal_state: TerminalState | None = None


class AuditState(BaseModel):
    trace_id: str
    span_ids: list[str] = Field(default_factory=list)
    model_versions: dict[str, str] = Field(default_factory=dict)
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    redaction_applied: bool = False


class AgentGraphState(BaseModel):
    """Primary state object passed through LangGraph nodes."""

    ticket: TicketState
    context: ContextState = Field(default_factory=ContextState)
    classifier: ClassifierState = Field(default_factory=ClassifierState)
    risk: RiskState = Field(default_factory=RiskState)
    resolver: ResolverState = Field(default_factory=ResolverState)
    qa: QAState = Field(default_factory=QAState)
    tool_calls: ToolCallsState = Field(default_factory=ToolCallsState)
    rag: RAGState = Field(default_factory=RAGState)
    memory: MemoryState = Field(default_factory=MemoryState)
    outputs: OutputsState = Field(default_factory=OutputsState)
    control: ControlState = Field(default_factory=ControlState)
    audit: AuditState

    def record_tool_call(self, call: ToolCall) -> None:
        self.tool_calls.calls.append(call)

    def set_terminal(self, state: TerminalState) -> None:
        self.control.terminal_state = state

    def next(self, node_name: str) -> None:
        self.control.next_node = node_name

    model_config = {
        "validate_assignment": True,
        "extra": "forbid",
    }
