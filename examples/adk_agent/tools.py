
"""
Wrapped tool definitions for ADK agent.

Shows how to define corrigible tools that can be shared
across multiple agents or deployed as standalone MCP tools.
"""

from corrigible_mcp.integrations.adk import CorrigibleTool, adk_tool
from corrigible_mcp.core import ConfidenceConfig, ConsequenceLevel


# --- Approach 1: CorrigibleTool class ---

async def _raw_search(query: str, limit: int = 10) -> dict:
    """Raw search function — the corrigible wrapper adds the intelligence."""
    results = [
        {"id": f"doc_{i}", "title": f"Result {i}", "relevance": 0.9 - i * 0.1}
        for i in range(min(limit, 5))
    ]
    return {
        "result": results,
        "_relevance_scores": [r["relevance"] for r in results],
    }


search_tool = CorrigibleTool(
    name="search_knowledge",
    func=_raw_search,
    consequence=ConsequenceLevel.LOW,
    confidence_config=ConfidenceConfig(
        method_name="vertex_search",
        high_threshold=0.8,
        min_results_for_high=3,
    ),
    description="Search the enterprise knowledge base",
)


# --- Approach 2: @adk_tool decorator ---

@adk_tool(
    name="classify_document",
    consequence=ConsequenceLevel.MEDIUM,
    halt_on_contradiction=True,
)
async def classify_document(text: str, category_hint: str = "") -> dict:
    """Classify a document into the knowledge taxonomy."""
    return {
        "classification": "RESEARCH_NOTE",
        "confidence_basis": "keyword match + embedding similarity",
    }


@adk_tool(
    name="archive_document",
    consequence=ConsequenceLevel.HIGH,
    description="Move a document to the archive — irreversible",
)
async def archive_document(doc_id: str, reason: str) -> dict:
    """Archive a document. HIGH consequence — requires approval."""
    return {"archived": True, "doc_id": doc_id}
