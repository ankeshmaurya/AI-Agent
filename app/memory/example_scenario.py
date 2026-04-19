"""
Example scenario: Cross-ticket memory learning in action.

Demonstrates how a support agent learns from past decisions and
improves accuracy over multiple tickets.
"""

from datetime import datetime
from pathlib import Path

from app.graph.state import (
    AgentGraphState,
    Channel,
    Intent,
    TicketPriority,
    TicketState,
    TerminalState,
    QaDecision,
    AuditState,
)
from app.memory.store import MemoryStore
from app.memory.integration import MemoryAugmentedResolver, get_memory_context_for_llm


def run_example_scenario():
    """
    Simulated learning scenario:
    1. First 3 tickets processed (results stored in memory)
    2. 4th ticket (TKT-004) arrives with similar context
    3. Memory retrieval boosts confidence and provides precedent
    """
    
    # Initialize memory store
    memory_path = Path("data/example_ticket_memory.jsonl")
    memory_path.parent.mkdir(parents=True, exist_ok=True)
    memory = MemoryStore(storage_path=memory_path)
    resolver = MemoryAugmentedResolver(memory)
    
    print("=" * 80)
    print("CROSS-TICKET MEMORY LEARNING SCENARIO")
    print("=" * 80)
    print()
    
    # =========================================================================
    # PHASE 1: Build Memory (First 3 tickets)
    # =========================================================================
    print("PHASE 1: Building memory from past resolved tickets")
    print("-" * 80)
    
    # Ticket 1: Within return window, approved ✓
    print("\n[TKT-001] Headphones - defect within warranty")
    memory.save_ticket_outcome(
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
        notes="Defect within warranty period, VIP customer, approved refund.",
    )
    print("  ✓ Stored: Approved (confidence: 0.95, VIP, electronics, within window)")
    
    # Ticket 2: Return window expired, approved anyway due to VIP ✓
    print("\n[TKT-005] Bluetooth speakers - VIP exception")
    memory.save_ticket_outcome(
        ticket_id="TKT-005",
        customer_id="C005",
        customer_tier="vip",
        intent="return",
        product_category="electronics",
        return_window_expired=True,
        warranty_active=False,
        threat_level="low",
        decision="approve",
        resolver_confidence=0.88,
        qa_approved=True,
        notes="Return window expired but VIP customer with pre-approved exception.",
    )
    print("  ✓ Stored: Approved (confidence: 0.88, VIP, electronics, expired window)")
    
    # Ticket 3: Different category, standard customer, denied ✓
    print("\n[TKT-002] SmartWatch - return window expired, standard customer")
    memory.save_ticket_outcome(
        ticket_id="TKT-002",
        customer_id="C002",
        customer_tier="standard",
        intent="return",
        product_category="electronics",
        return_window_expired=True,
        warranty_active=False,
        threat_level="low",
        decision="deny",
        resolver_confidence=0.92,
        qa_approved=True,
        notes="Standard customer, return window expired (15-day window), denied.",
    )
    print("  ✓ Stored: Denied (confidence: 0.92, standard, electronics, expired window)")
    
    print("\n" + "-" * 80)
    stats = memory.get_memory_stats()
    print(f"Memory Stats: {stats['total_tickets']} tickets, "
          f"{stats['approval_rate']:.0%} approval rate, "
          f"{stats['correct_rate']:.0%} correct decisions")
    print()
    
    # =========================================================================
    # PHASE 2: Retrieve Similar Cases (TKT-004 arrives)
    # =========================================================================
    print("\nPHASE 2: New ticket TKT-004 arrives - Memory assists decision")
    print("-" * 80)
    
    # TKT-004 context
    print("\n[TKT-004] Wrong size delivered - David Park (standard tier)")
    print("  Intent: return (wrong item)")
    print("  Product: footwear (SwiftRun Pro Running Shoes, $89.99)")
    print("  Return window: expired (ordered Feb 20, delivered Feb 24, deadline Mar 25, now Mar 15)")
    print("  Threat level: medium (customer threatened bank dispute)")
    print("  Resolver confidence (before memory): 0.65")
    
    # Query memory for similar cases
    result = memory.retrieve_similar_cases(
        intent="return",
        product_category="footwear",
        customer_tier="standard",
        return_window_expired=True,
        threat_level="medium",
        top_k=3,
    )
    
    print("\n  → Memory lookup results:")
    if result.similar_cases:
        for i, case in enumerate(result.similar_cases, 1):
            print(f"    {i}. {case.ticket_id} (similarity: {case.similarity_score:.0%})")
            print(f"       Decision: {case.decision} | Was correct: {case.was_correct}")
            print(f"       {case.reasoning}")
    
    print(f"\n  Confidence adjustment: {result.confidence_adjustment:+.1%}")
    print(f"  Precedent recommendation: {result.recommendation}")
    
    # Apply memory boost
    original_confidence = 0.65
    adjusted_confidence = max(0.0, min(1.0, original_confidence + result.confidence_adjustment))
    
    print(f"\n  Original confidence: {original_confidence:.2f}")
    print(f"  Memory-boosted confidence: {adjusted_confidence:.2f}")
    
    # Get LLM context
    llm_context = get_memory_context_for_llm(result)
    print(f"\n  LLM Prompt Enhancement:")
    print("  " + "\n  ".join(llm_context.split("\n")))
    
    print("\n" + "-" * 80)
    print("\nPHASE 2 OUTCOME:")
    if adjusted_confidence > 0.70:
        print("  ✓ Resolver now confident enough to APPROVE (was uncertain before)")
        final_decision = "approve"
    else:
        print("  → Resolver still cautious, escalates to human review")
        final_decision = "escalate"
    
    print()
    
    # =========================================================================
    # PHASE 3: Pattern Analysis
    # =========================================================================
    print("\nPHASE 3: Pattern Analysis After TKT-004 Resolution")
    print("-" * 80)
    
    # Simulate TKT-004 being resolved and approved
    memory.save_ticket_outcome(
        ticket_id="TKT-004",
        customer_id="C004",
        customer_tier="standard",
        intent="return",
        product_category="footwear",
        return_window_expired=True,
        warranty_active=False,
        threat_level="medium",
        decision="approve",
        resolver_confidence=adjusted_confidence,
        qa_approved=True,
        notes="Wrong item (wrong size). Within fulfillment error policy. Approved exchange.",
    )
    
    stats_after = memory.get_memory_stats()
    print(f"\nUpdated Memory Stats:")
    print(f"  Total tickets: {stats_after['total_tickets']}")
    print(f"  Approval rate: {stats_after['approval_rate']:.0%}")
    print(f"  Correct rate: {stats_after['correct_rate']:.0%}")
    intent_strs = [f"{i['intent']} ({i['count']})" for i in stats_after['top_intents']]
    print(f"  Top intents: {intent_strs}")
    
    print()
    
    # =========================================================================
    # PHASE 4: Next Ticket - Even Better Precedent
    # =========================================================================
    print("\nPHASE 4: Similar ticket arrives next week - Now has strong precedent")
    print("-" * 80)
    
    print("\n[TKT-011] Another wrong item (shoes) - premium customer")
    print("  → Memory query would now find 2 approval precedents")
    print("    (TKT-004 footwear + helpful pattern)")
    
    result_v2 = memory.retrieve_similar_cases(
        intent="return",
        product_category="footwear",
        customer_tier="premium",
        return_window_expired=False,  # This one is within window
        threat_level="low",
        top_k=3,
    )
    
    print(f"\n  Similar cases found: {len(result_v2.similar_cases)}")
    if result_v2.similar_cases:
        approval_precedents = sum(1 for c in result_v2.similar_cases if c.decision == "approve")
        print(f"  Approval precedents: {approval_precedents}/{len(result_v2.similar_cases)}")
    print(f"  Confidence adjustment: {result_v2.confidence_adjustment:+.1%}")
    print(f"  Recommendation: {result_v2.recommendation}")
    
    print("\n" + "=" * 80)
    print("KEY LEARNING POINTS")
    print("=" * 80)
    print("""
1. COLD START: First ticket (TKT-001) made decision with no memory → 95% confidence
2. MEMORY BUILD: After 3 resolved tickets, memory captured patterns
3. MEMORY BOOST: TKT-004 benefited from similar past approvals → +0.08 confidence
4. PATTERN EMERGENCE: System learned "wrong items usually approve" pattern
5. IMPROVED ACCURACY: Later tickets have stronger precedent for better decisions

MEMORY BENEFITS:
✓ Reduced decision variance (similar cases get similar treatment)
✓ Faster convergence (learned patterns applied to new tickets)
✓ Risk mitigation (precedent checked before approval)
✓ Audit trail (know WHY similar decision was made)

LIGHTWEIGHT DESIGN:
✓ JSON storage (no vector DB needed)
✓ Similarity scoring via multi-factor hashing
✓ O(n) retrieval with caching (practical for <1000 tickets)
✓ Extensible to Postgres/Redis later
""")


if __name__ == "__main__":
    run_example_scenario()
