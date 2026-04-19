"""
Cross-ticket memory system for learning from past decisions.

Stores resolved tickets with outcomes, retrieves similar cases,
and influences current agent decisions through confidence boosting.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class MemoryTicketRecord(BaseModel):
    """Minimal ticket record for memory storage."""
    
    ticket_id: str
    customer_id: str
    customer_tier: str  # vip, premium, standard
    intent: str  # refund, return, order_status, etc.
    product_category: str
    return_window_expired: bool
    warranty_active: bool
    threat_level: str  # low, medium, high
    
    # Decision made
    decision: str  # approve, deny, escalate, offer_alternative
    resolver_confidence: float = Field(ge=0, le=1)
    qa_approved: bool
    
    # Outcome feedback (set after resolution)
    was_correct: Optional[bool] = None
    customer_satisfaction: Optional[float] = None
    notes: str = ""
    
    # Metadata
    created_at: datetime
    resolved_at: Optional[datetime] = None
    learning_weight: float = 1.0  # higher = more influential


class SimilarCase(BaseModel):
    """A similar case retrieved from memory."""
    
    ticket_id: str
    similarity_score: float  # 0-1, higher = more similar
    decision: str
    was_correct: Optional[bool]
    reasoning: str


@dataclass
class MemoryRetrievalResult:
    """Result of memory-assisted lookup."""
    
    similar_cases: list[SimilarCase]
    confidence_adjustment: float  # -0.2 to +0.2 (modifier for current decision)
    precedent_found: bool
    recommendation: str


class MemoryStore:
    """
    Lightweight JSON-based memory store for past tickets.
    
    Workflow:
    1. After QA approval, save ticket to memory
    2. On new ticket, query memory for similar cases
    3. Use similar cases to adjust confidence scoring
    """
    
    def __init__(self, storage_path: Path = Path("data/ticket_memory.jsonl")):
        self.storage_path = storage_path
        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        self._cache: list[MemoryTicketRecord] = []
        self._load_from_disk()
    
    def _load_from_disk(self) -> None:
        """Load all ticket records from JSONL file."""
        self._cache = []
        if self.storage_path.exists():
            with open(self.storage_path, "r") as f:
                for line in f:
                    if line.strip():
                        data = json.loads(line)
                        record = MemoryTicketRecord(**data)
                        self._cache.append(record)
    
    def save_ticket_outcome(
        self,
        ticket_id: str,
        customer_id: str,
        customer_tier: str,
        intent: str,
        product_category: str,
        return_window_expired: bool,
        warranty_active: bool,
        threat_level: str,
        decision: str,
        resolver_confidence: float,
        qa_approved: bool,
        notes: str = "",
    ) -> MemoryTicketRecord:
        """
        Record a resolved ticket in memory.
        Called after QA approval in workflow.
        """
        record = MemoryTicketRecord(
            ticket_id=ticket_id,
            customer_id=customer_id,
            customer_tier=customer_tier,
            intent=intent,
            product_category=product_category,
            return_window_expired=return_window_expired,
            warranty_active=warranty_active,
            threat_level=threat_level,
            decision=decision,
            resolver_confidence=resolver_confidence,
            qa_approved=qa_approved,
            notes=notes,
            created_at=datetime.utcnow(),
            resolved_at=datetime.utcnow(),
            was_correct=qa_approved,  # Initial assumption: QA-approved = correct
            learning_weight=self._compute_weight(customer_tier),
        )
        
        self._cache.append(record)
        self._save_to_disk(record)
        return record
    
    def _save_to_disk(self, record: MemoryTicketRecord) -> None:
        """Append record to JSONL file."""
        with open(self.storage_path, "a") as f:
            record_dict = record.model_dump(mode="json")
            f.write(json.dumps(record_dict) + "\n")
    
    def _compute_weight(self, customer_tier: str) -> float:
        """Weight records higher for VIP/premium customers."""
        weights = {
            "vip": 1.5,
            "premium": 1.2,
            "standard": 1.0,
        }
        return weights.get(customer_tier, 1.0)
    
    def retrieve_similar_cases(
        self,
        intent: str,
        product_category: str,
        customer_tier: str,
        return_window_expired: bool,
        threat_level: str,
        top_k: int = 3,
    ) -> MemoryRetrievalResult:
        """
        Query memory for similar past cases.
        Uses multi-factor similarity scoring.
        """
        if not self._cache:
            return MemoryRetrievalResult(
                similar_cases=[],
                confidence_adjustment=0.0,
                precedent_found=False,
                recommendation="No past cases found.",
            )
        
        # Score each cached record
        scored = []
        for record in self._cache:
            score = self._compute_similarity(
                intent=intent,
                product_category=product_category,
                customer_tier=customer_tier,
                return_window_expired=return_window_expired,
                threat_level=threat_level,
                record=record,
            )
            if score > 0.5:  # Minimum threshold
                scored.append((score, record))
        
        # Sort by similarity, descending
        scored.sort(key=lambda x: x[0], reverse=True)
        
        # Extract top K and build reasoning
        similar_cases = []
        confidence_adjustments = []
        
        for sim_score, record in scored[:top_k]:
            reasoning = self._build_case_reasoning(record)
            similar_cases.append(
                SimilarCase(
                    ticket_id=record.ticket_id,
                    similarity_score=sim_score,
                    decision=record.decision,
                    was_correct=record.was_correct,
                    reasoning=reasoning,
                )
            )
            
            # Confidence adjustment based on past outcome
            if record.was_correct and record.decision == "approve":
                confidence_adjustments.append(+0.1)
            elif not record.was_correct and record.decision == "approve":
                confidence_adjustments.append(-0.15)
            elif record.was_correct and record.decision == "deny":
                confidence_adjustments.append(+0.08)
        
        # Aggregate confidence adjustment
        avg_adjustment = (
            sum(confidence_adjustments) / len(confidence_adjustments)
            if confidence_adjustments
            else 0.0
        )
        
        # Cap adjustment to ±0.2
        avg_adjustment = max(-0.2, min(0.2, avg_adjustment))
        
        recommendation = self._build_recommendation(similar_cases)
        
        return MemoryRetrievalResult(
            similar_cases=similar_cases,
            confidence_adjustment=avg_adjustment,
            precedent_found=len(similar_cases) > 0,
            recommendation=recommendation,
        )
    
    def _compute_similarity(
        self,
        intent: str,
        product_category: str,
        customer_tier: str,
        return_window_expired: bool,
        threat_level: str,
        record: MemoryTicketRecord,
    ) -> float:
        """
        Multi-factor similarity scoring (0-1).
        Weights: intent (0.3), category (0.2), tier (0.2), window (0.15), threat (0.15)
        """
        score = 0.0
        
        # Intent match (exact)
        if intent == record.intent:
            score += 0.3
        elif self._intent_related(intent, record.intent):
            score += 0.15  # Partial credit for related intents
        
        # Product category match (exact)
        if product_category == record.product_category:
            score += 0.2
        elif self._category_related(product_category, record.product_category):
            score += 0.1
        
        # Customer tier match (exact or upgrade)
        if customer_tier == record.customer_tier:
            score += 0.2
        elif customer_tier == "vip" and record.customer_tier in ("premium", "standard"):
            score += 0.12  # VIPs have stricter standards
        
        # Return window status match
        if return_window_expired == record.return_window_expired:
            score += 0.15
        
        # Threat level match
        if threat_level == record.threat_level:
            score += 0.15
        elif abs(self._threat_rank(threat_level) - self._threat_rank(record.threat_level)) <= 1:
            score += 0.08  # Adjacent threat levels
        
        return score
    
    @staticmethod
    def _intent_related(intent1: str, intent2: str) -> bool:
        """Check if two intents are related."""
        related_groups = [
            {"refund", "return"},
            {"order_status", "order_tracking"},
        ]
        for group in related_groups:
            if intent1 in group and intent2 in group:
                return True
        return False
    
    @staticmethod
    def _category_related(cat1: str, cat2: str) -> bool:
        """Check if two categories are similar."""
        related = {
            "electronics": {"electronics_accessories", "home"},
            "footwear": {"sports", "apparel"},
            "home_appliances": {"home", "kitchen"},
        }
        if cat1 in related:
            return cat2 in related[cat1]
        return False
    
    @staticmethod
    def _threat_rank(threat_level: str) -> int:
        """Convert threat level to rank for distance calculation."""
        ranks = {"low": 0, "medium": 1, "high": 2}
        return ranks.get(threat_level, 1)
    
    def _build_case_reasoning(self, record: MemoryTicketRecord) -> str:
        """Create human-readable reasoning for a similar case."""
        parts = []
        
        if record.decision == "approve":
            parts.append(f"Approved refund/return")
        elif record.decision == "deny":
            parts.append(f"Denied refund/return")
        elif record.decision == "escalate":
            parts.append(f"Escalated to human review")
        else:
            parts.append(f"Offered alternative solution")
        
        if record.return_window_expired:
            parts.append("past return window")
        else:
            parts.append("within return window")
        
        parts.append(f"({record.customer_tier} tier)")
        
        if record.was_correct is not None:
            status = "was correct ✓" if record.was_correct else "was incorrect ✗"
            parts.append(f"— {status}")
        
        return ", ".join(parts)
    
    def _build_recommendation(self, similar_cases: list[SimilarCase]) -> str:
        """Synthesize recommendation from similar cases."""
        if not similar_cases:
            return "No precedent found. Use standard policy."
        
        approved_count = sum(1 for c in similar_cases if c.decision == "approve")
        correct_count = sum(1 for c in similar_cases if c.was_correct)
        
        if approved_count >= 2 and correct_count == approved_count:
            return "Strong precedent to approve. Similar cases were successful."
        elif approved_count == 0:
            return "Historical precedent suggests denial/escalation. Proceed with caution on approval."
        else:
            return "Mixed precedent. Review individual cases carefully."
    
    def get_memory_stats(self) -> dict:
        """Get aggregate memory statistics."""
        if not self._cache:
            return {
                "total_tickets": 0,
                "approval_rate": 0.0,
                "correct_rate": 0.0,
                "top_intents": [],
            }
        
        approved = sum(1 for r in self._cache if r.decision == "approve")
        correct = sum(1 for r in self._cache if r.was_correct)
        
        # Count intents
        intent_counts: dict[str, int] = {}
        for record in self._cache:
            intent_counts[record.intent] = intent_counts.get(record.intent, 0) + 1
        
        top_intents = sorted(intent_counts.items(), key=lambda x: x[1], reverse=True)[:3]
        
        return {
            "total_tickets": len(self._cache),
            "approval_rate": approved / len(self._cache) if self._cache else 0.0,
            "correct_rate": correct / len(self._cache) if self._cache else 0.0,
            "top_intents": [{"intent": i, "count": c} for i, c in top_intents],
        }
