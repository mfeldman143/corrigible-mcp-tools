
"""
Research Agent — searches knowledge and returns results with confidence.

In an A2A multi-agent setup, this agent:
  1. Receives a research query from the synthesis agent
  2. Searches using corrigible tools (with confidence signals)
  3. Returns A2A task response enriched with ConfidenceMetadata
  4. Advertises corrigibility capabilities in its Agent Card

The synthesis agent reads the confidence metadata to decide
whether to trust, verify, or escalate.
"""

from corrigible_mcp.integrations.adk import adk_tool
from corrigible_mcp.integrations.a2a import (
    A2AConfidenceMetadata,
    A2AAgentCardExtension,
    wrap_a2a_response,
)
from corrigible_mcp.core import ConfidenceConfig, ConsequenceLevel


# --- Agent Card Extension ---
# Advertise corrigibility capabilities to other agents
AGENT_CARD_EXTENSION = A2AAgentCardExtension(
    provides_confidence=True,
    supports_checkpoints=False,      # research is read-only
    supports_circuit_breakers=True,
    max_consequence_level="LOW",     # no writes
    audit_trail_available=True,
)


# --- Corrigible Search Tool ---
@adk_tool(
    name="search_knowledge",
    consequence=ConsequenceLevel.LOW,
    confidence_config=ConfidenceConfig(
        method_name="vertex_vector_search",
        high_threshold=0.85,
        min_results_for_high=3,
    ),
)
async def search_knowledge(query: str) -> dict:
    """Search the knowledge base with confidence signals."""
    # In production: calls Vertex AI Search or BigQuery VECTOR_SEARCH
    results = [
        {"id": "prop_1", "text": "Q3 revenue grew 12%", "relevance": 0.92},
        {"id": "prop_2", "text": "Market share stable", "relevance": 0.78},
    ]
    return {
        "result": results,
        "_relevance_scores": [r["relevance"] for r in results],
    }


async def handle_a2a_task(task_request: dict) -> dict:
    """
    A2A task handler — called when another agent delegates research.

    Returns enriched response with confidence metadata so the
    requesting agent can make informed routing decisions.
    """
    query = task_request.get("query", "")

    # Execute search with corrigible tool
    search_result = await search_knowledge.func(query=query)

    # Extract confidence from tool result
    confidence = search_result.get("confidence", {})

    # Build A2A confidence metadata
    metadata = A2AConfidenceMetadata(
        confidence_score=confidence.get("score", 0.0),
        confidence_level=confidence.get("level", "UNKNOWN"),
        confidence_method=confidence.get("method", "unknown"),
        confidence_basis=confidence.get("basis", ""),
        circuit_state="CLOSED",
        tools_used=1,
        escalations=0,
    )

    # Wrap the task result with confidence metadata
    task_result = {
        "status": "completed",
        "artifacts": [
            {
                "type": "research_results",
                "data": search_result.get("result", []),
            }
        ],
    }

    return wrap_a2a_response(task_result, metadata)
