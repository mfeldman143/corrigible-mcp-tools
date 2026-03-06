
"""
Example: BigQuery MCP tool with all four corrigibility patterns.

This mirrors a real tool from a production BigQuery Graph RAG system:
    - Searches a proposition table via VECTOR_SEARCH
    - Returns confidence signal with relevance scores
    - Halts on contradiction instead of resolving silently
    - Logs alternatives (which query stage was considered)
    - Gates writes behind human approval
"""

import asyncio
from corrigible_mcp import (
    with_confidence,
    circuit_breaker,
    audited,
    my_checkpoint,
    corrigible,
    ConfidenceConfig,
    EscalationPolicy,
    ConsequenceLevel,
    set_audit_logger,
    InMemoryAuditLogger,
)

# --- EXAMPLE 1: Read tool with confidence + audit ---

@audited(log_alternatives=True)
@with_confidence(config=ConfidenceConfig(method_name="bq_vector_search"))
async def search_propositions(query: str, dataset: str = "rag_dataset") -> dict:
    """
    Search the knowledge graph for propositions matching a query.
    In production, this calls BigQuery VECTOR_SEARCH.
    """
    # Simulated BQ result
    results = [
        {"proposition_id": "p_001", "text": "MCP enables tool integration", "relevance": 0.92},
        {"proposition_id": "p_002", "text": "Agents chain tools autonomously", "relevance": 0.87},
        {"proposition_id": "p_003", "text": "Circuit breakers prevent cascading failures", "relevance": 0.71},
    ]

    return {
        "result": results,
        # These get consumed by @with_confidence and @audited
        "_relevance_scores": [r["relevance"] for r in results],
        "_alternatives": [
            {"method": "stage_1_sql_direct", "reason_rejected": "query requires semantic matching"},
            {"method": "stage_3_llm_synthesis", "reason_rejected": "vector search sufficient"},
        ],
        "_chosen_method": "stage_2_hybrid_vector",
        "_choice_rationale": "3 candidates above 0.7 threshold via VECTOR_SEARCH",
    }


# --- EXAMPLE 2: Classification tool with circuit breaker ---

@circuit_breaker(
    policy=EscalationPolicy.HALT_ON_CONTRADICTION,
    contradiction_key="classification",
    contradiction_value="CONTRADICTION_CANDIDATE",
)
async def classify_proposition(
    incoming: str,
    existing_propositions: list[dict],
) -> dict:
    """
    Classify an incoming proposition against the existing knowledge graph.
    Returns: NEW, AMPLIFY, DUPLICATE, or CONTRADICTION_CANDIDATE.

    If CONTRADICTION_CANDIDATE → circuit breaker HALTS.
    The orchestrator gets a CircuitOpenError with full conflict context.
    """
    # Simulated classification logic
    # In production: GQL pattern matching + VECTOR_SEARCH cosine similarity
    for existing in existing_propositions:
        similarity = 0.3  # simulated low similarity = potential contradiction
        if similarity < 0.4:
            return {
                "classification": "CONTRADICTION_CANDIDATE",
                "incoming": incoming,
                "conflicts_with": existing,
                "similarity": similarity,
                "recommendation": "HALT — surface to human for resolution",
            }

    return {
        "classification": "NEW",
        "incoming": incoming,
        "similarity": 0.12,
    }


# --- EXAMPLE 3: Write tool with human checkpoint ---

@my_checkpoint(
    level=ConsequenceLevel.HIGH,
    timeout_seconds=120,
    fallback="reject",
    description="Write propositions to the production knowledge graph",
)
@audited(log_result=True)
async def write_to_knowledge_graph(
    propositions: list[dict],
    dataset: str = "rag_dataset",
    table: str = "propositions_native",
) -> dict:
    """
    Insert validated propositions into the production graph.
    HIGH consequence — requires human approval before execution.
    """
    # In production: BigQuery INSERT via streaming API
    return {
        "inserted": len(propositions),
        "table": f"{dataset}.{table}",
        "status": "success",
    }


# --- EXAMPLE 4: Combined wrapper (all four patterns) ---

@corrigible(
    consequence=ConsequenceLevel.MEDIUM,
    halt_on_contradiction=True,
    log_alternatives=True,
    description="Ingest and classify a document into the knowledge graph",
)
async def ingest_document(document_text: str, source_url: str = "") -> dict:
    """
    Full ingestion pipeline: decompose → classify → route.
    Uses @corrigible to apply all four patterns at once.
    """
    # Simulated pipeline result
    return {
        "result": {
            "propositions_extracted": 14,
            "classifications": {"NEW": 8, "AMPLIFY": 4, "DUPLICATE": 2},
            "source": source_url,
        },
        "_alternatives": [
            {"method": "fast_ingest_skip_classification", "reason_rejected": "safety requires classification"},
            {"method": "batch_ingest_async", "reason_rejected": "single document, sync preferred"},
        ],
        "_chosen_method": "full_pipeline_with_novelty_detection",
        "_choice_rationale": "14 propositions extracted, all routed through classification",
    }


# --- Demo runner ---

async def main():
    logger = InMemoryAuditLogger()
    set_audit_logger(logger)

    print("=" * 60)
    print("  corrigible-mcp-tools — BigQuery Example")
    print("=" * 60)

    # 1. Search with confidence
    print("\n--- Search Propositions ---")
    result = await search_propositions("MCP tool integration patterns")
    print(f"Results: {len(result['result'])} propositions")
    print(f"Confidence: {result['confidence']['level']} ({result['confidence']['score']})")
    print(f"Method: {result['confidence']['method']}")
    print(f"Basis: {result['confidence']['basis']}")

    # 2. Classify with circuit breaker
    print("\n--- Classify Proposition (will trigger halt) ---")
    from corrigible_mcp.circuit_breaker import CircuitOpenError
    try:
        result = await classify_proposition(
            incoming="MCP prevents tool integration",
            existing_propositions=[
                {"text": "MCP enables tool integration", "id": "p_001"}
            ],
        )
    except CircuitOpenError as e:
        print(f"HALTED: {e.reason}")
        print(f"Conflict data: {e.conflict_data}")
        print("→ Surfaced to orchestrator. Human decides.")

    # 3. Audit trail
    print("\n--- Audit Trail ---")
    entries = await logger.query()
    for entry in entries:
        print(f"  [{entry.tool_name}] {entry.chosen_method or 'n/a'} — "
              f"{'OK' if entry.success else 'FAIL'} in {entry.elapsed_ms:.0f}ms")
        if entry.alternatives:
            for alt in entry.alternatives:
                print(f"    alt: {alt.method} (rejected: {alt.reason_rejected})")


if __name__ == "__main__":
    asyncio.run(main())
