"""Unit tests for cross-ticket memory system."""

import pytest
from pathlib import Path
import tempfile
from datetime import datetime

from app.memory.store import MemoryStore, MemoryTicketRecord
from app.memory.integration import MemoryAugmentedResolver, get_memory_context_for_llm


@pytest.fixture
def temp_memory():
    """Create a temporary memory store for testing."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "test_memory.jsonl"
        memory = MemoryStore(storage_path=path)
        yield memory


class TestMemoryStore:
    """Tests for MemoryStore core functionality."""
    
    def test_save_and_load(self, temp_memory):
        """Test saving a ticket record and loading it back."""
        record = temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="vip",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.95,
            qa_approved=True,
            notes="Test note",
        )
        
        assert record.ticket_id == "TKT-001"
        assert record.was_correct is True
        assert len(temp_memory._cache) == 1
    
    def test_persistence(self, temp_memory):
        """Test that records persist to disk."""
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="vip",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.95,
            qa_approved=True,
        )
        
        # Reload from disk
        memory2 = MemoryStore(storage_path=temp_memory.storage_path)
        assert len(memory2._cache) == 1
        assert memory2._cache[0].ticket_id == "TKT-001"
    
    def test_empty_memory_retrieval(self, temp_memory):
        """Test retrieval on empty memory."""
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="electronics",
            customer_tier="standard",
            return_window_expired=False,
            threat_level="low",
        )
        
        assert result.similar_cases == []
        assert result.precedent_found is False
        assert result.confidence_adjustment == 0.0


class TestSimilarityScoring:
    """Tests for similarity scoring logic."""
    
    def test_exact_match_all_factors(self, temp_memory):
        """Test perfect similarity (all factors match)."""
        # Store baseline
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        # Query with identical context
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="electronics",
            customer_tier="standard",
            return_window_expired=False,
            threat_level="low",
        )
        
        assert result.precedent_found is True
        assert result.similar_cases[0].similarity_score > 0.9
    
    def test_partial_match(self, temp_memory):
        """Test partial similarity (some factors match)."""
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        # Query with different category to get partial match
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="footwear",  # Different category
            customer_tier="standard",
            return_window_expired=False,
            threat_level="low",
        )
        
        assert result.precedent_found is True
        # Partial match should be >0.5 (at least intent, tier, window match)
        assert result.similar_cases[0].similarity_score > 0.5
    
    def test_no_match_threshold(self, temp_memory):
        """Test that records below threshold are excluded."""
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        # Query with completely different context
        result = temp_memory.retrieve_similar_cases(
            intent="technical_issue",  # Different
            product_category="footwear",  # Different
            customer_tier="vip",  # Different
            return_window_expired=True,  # Different
            threat_level="high",  # Different
        )
        
        assert result.precedent_found is False
        assert result.similar_cases == []


class TestConfidenceAdjustment:
    """Tests for confidence adjustment calculation."""
    
    def test_approve_boost_when_correct(self, temp_memory):
        """Test positive boost when similar approved case was correct."""
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="electronics",
            customer_tier="standard",
            return_window_expired=False,
            threat_level="low",
        )
        
        # Similar approved case that was correct → should boost
        assert result.confidence_adjustment > 0
        assert result.confidence_adjustment <= 0.2  # Capped
    
    def test_deny_boost_when_correct(self, temp_memory):
        """Test positive boost when similar denied case was correct."""
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=True,
            warranty_active=False,
            threat_level="low",
            decision="deny",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="electronics",
            customer_tier="standard",
            return_window_expired=True,
            threat_level="low",
        )
        
        # Similar denied case that was correct → should boost (positive)
        assert result.confidence_adjustment >= 0
        assert result.confidence_adjustment <= 0.2
    
    def test_adjustment_capped(self, temp_memory):
        """Test that adjustment is capped at ±0.2."""
        # Add 5 identical records
        for i in range(5):
            temp_memory.save_ticket_outcome(
                ticket_id=f"TKT-{i:03d}",
                customer_id="C001",
                customer_tier="standard",
                intent="refund",
                product_category="electronics",
                return_window_expired=False,
                warranty_active=True,
                threat_level="low",
                decision="approve",
                resolver_confidence=0.9,
                qa_approved=True,
            )
        
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="electronics",
            customer_tier="standard",
            return_window_expired=False,
            threat_level="low",
        )
        
        # Even with 5 matches, should be capped at 0.2
        assert abs(result.confidence_adjustment) <= 0.2


class TestMemoryStats:
    """Tests for memory statistics."""
    
    def test_empty_stats(self, temp_memory):
        """Test stats on empty memory."""
        stats = temp_memory.get_memory_stats()
        
        assert stats['total_tickets'] == 0
        assert stats['approval_rate'] == 0.0
        assert stats['correct_rate'] == 0.0
        assert stats['top_intents'] == []
    
    def test_approval_rate_calculation(self, temp_memory):
        """Test approval rate calculation."""
        # Add 3 approved, 1 denied
        for i in range(3):
            temp_memory.save_ticket_outcome(
                ticket_id=f"TKT-{i:03d}",
                customer_id="C001",
                customer_tier="standard",
                intent="refund",
                product_category="electronics",
                return_window_expired=False,
                warranty_active=True,
                threat_level="low",
                decision="approve",
                resolver_confidence=0.9,
                qa_approved=True,
            )
        
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-003",
            customer_id="C001",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=True,
            warranty_active=False,
            threat_level="low",
            decision="deny",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        stats = temp_memory.get_memory_stats()
        assert stats['total_tickets'] == 4
        assert stats['approval_rate'] == 0.75
        assert stats['correct_rate'] == 1.0


class TestIntegration:
    """Tests for MemoryAugmentedResolver integration."""
    
    def test_memory_context_formatting(self, temp_memory):
        """Test LLM context formatting."""
        temp_memory.save_ticket_outcome(
            ticket_id="TKT-001",
            customer_id="C001",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="electronics",
            customer_tier="standard",
            return_window_expired=False,
            threat_level="low",
        )
        
        context = get_memory_context_for_llm(result)
        
        assert "TKT-001" in context
        assert "similarity" in context.lower()
        assert "confidence adjustment" in context.lower()
    
    def test_memory_context_empty(self, temp_memory):
        """Test context formatting with no precedent."""
        result = temp_memory.retrieve_similar_cases(
            intent="refund",
            product_category="electronics",
            customer_tier="standard",
            return_window_expired=False,
            threat_level="low",
        )
        
        context = get_memory_context_for_llm(result)
        
        assert "No similar past cases found" in context


class TestLearningWeights:
    """Tests for customer tier learning weights."""
    
    def test_vip_weight_higher(self, temp_memory):
        """Test that VIP tickets have higher learning weight."""
        vip_record = temp_memory.save_ticket_outcome(
            ticket_id="TKT-VIP",
            customer_id="C001",
            customer_tier="vip",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        standard_record = temp_memory.save_ticket_outcome(
            ticket_id="TKT-STD",
            customer_id="C002",
            customer_tier="standard",
            intent="refund",
            product_category="electronics",
            return_window_expired=False,
            warranty_active=True,
            threat_level="low",
            decision="approve",
            resolver_confidence=0.9,
            qa_approved=True,
        )
        
        assert vip_record.learning_weight > standard_record.learning_weight


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
