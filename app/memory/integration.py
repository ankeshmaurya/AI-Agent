"""
Integration of memory system into LangGraph workflow.
Retrieves similar cases before decisions and adjusts confidence.
"""

from __future__ import annotations

from app.graph.state import AgentGraphState
from app.memory.store import MemoryStore, MemoryRetrievalResult


class MemoryAugmentedResolver:
    """
    Wrapper around resolver logic that consults memory
    before making decisions.
    """
    
    def __init__(self, memory: MemoryStore):
        self.memory = memory
    
    def enrich_state_with_memory(
        self,
        state: AgentGraphState,
    ) -> AgentGraphState:
        """
        Query memory and add similar cases + confidence adjustments
        to the state before resolver decision.
        """
        # Extract context from current state
        result = self.memory.retrieve_similar_cases(
            intent=state.classifier.intent.value if state.classifier.intent else "unknown",
            product_category=state.ticket.product_category or "unknown",
            customer_tier=state.ticket.customer_tier or "standard",
            return_window_expired=state.ticket.return_window_expired or False,
            threat_level=state.risk.threat_level or "low",
        )
        
        # Store memory result in state
        state.memory.similar_cases = result.similar_cases
        state.memory.confidence_adjustment = result.confidence_adjustment
        state.memory.precedent_found = result.precedent_found
        state.memory.memory_recommendation = result.recommendation
        
        # Adjust resolver confidence based on memory
        if result.precedent_found:
            original = state.resolver.resolver_confidence
            adjusted = max(0.0, min(1.0, original + result.confidence_adjustment))
            state.resolver.memory_boosted_confidence = adjusted
            state.memory.boost_applied = True
        
        return state
    
    def record_decision(
        self,
        state: AgentGraphState,
        decision: str,
    ) -> None:
        """
        After QA approval, record the ticket and decision in memory.
        Called at end of workflow.
        """
        if not state.qa.approved:
            return  # Only record approved decisions
        
        self.memory.save_ticket_outcome(
            ticket_id=state.ticket.ticket_id,
            customer_id=state.ticket.customer_id,
            customer_tier=state.ticket.customer_tier or "standard",
            intent=state.classifier.intent.value if state.classifier.intent else "unknown",
            product_category=state.ticket.product_category or "unknown",
            return_window_expired=state.ticket.return_window_expired or False,
            warranty_active=state.ticket.warranty_active or False,
            threat_level=state.risk.threat_level or "low",
            decision=decision,
            resolver_confidence=state.resolver.resolver_confidence,
            qa_approved=state.qa.approved,
            notes=state.audit.audit_trail[-1] if state.audit.audit_trail else "",
        )


def get_memory_context_for_llm(result: MemoryRetrievalResult) -> str:
    """
    Format memory retrieval result as context for LLM.
    Used to inject into resolver/risk prompts.
    """
    if not result.precedent_found:
        return "No similar past cases found in memory."
    
    lines = [
        f"Similar past cases (precedent):",
        result.recommendation,
        "",
    ]
    
    for i, case in enumerate(result.similar_cases, 1):
        lines.append(f"{i}. Case {case.ticket_id} (similarity: {case.similarity_score:.1%})")
        lines.append(f"   Decision: {case.decision}")
        lines.append(f"   Outcome: {'✓ Correct' if case.was_correct else '✗ Incorrect' if case.was_correct is False else 'Unknown'}")
        lines.append(f"   Reasoning: {case.reasoning}")
        lines.append("")
    
    lines.append(f"Confidence adjustment suggested: {result.confidence_adjustment:+.1%}")
    
    return "\n".join(lines)
