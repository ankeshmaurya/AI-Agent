from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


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


class TicketCategoryOutput(BaseModel):
    intent: Intent
    reasoning: str = Field(default="", description="Short reason for category assignment.")
    confidence: float = Field(ge=0.0, le=1.0)


class RiskPolicyOutput(BaseModel):
    risk_score: float = Field(ge=0.0, le=1.0)
    risk_flags: list[str] = Field(default_factory=list)
    requires_human_approval: bool = False
    allow_side_effects: bool = True
    reasoning: str = ""
    confidence: float = Field(ge=0.0, le=1.0)


class ResolutionPlanOutput(BaseModel):
    plan: str
    customer_response: str
    selected_tool: str | None = None
    tool_input: dict = Field(default_factory=dict)
    confidence: float = Field(ge=0.0, le=1.0)


class QAValidationOutput(BaseModel):
    decision: QaDecision
    grounded: bool
    policy_compliant: bool
    tone_ok: bool
    completeness_score: float = Field(ge=0.0, le=1.0)
    feedback: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
