
"""
ADK agent with corrigible tools — deployed to Vertex AI Agent Engine.

Demonstrates:
  - CorrigibleTool class with ADK registration
  - Confidence-routed tool dispatch
  - Circuit breaker escalation within ADK flow
  - Model Armor + corrigible layered defense
  - Firestore audit trail
"""

from corrigible_mcp.integrations.adk import adk_tool
from corrigible_mcp.core import ConfidenceConfig, ConsequenceLevel
from corrigible_mcp.backends.firestore import FirestoreAuditLogger
from corrigible_mcp.core.audit import set_audit_logger

# Configure audit backend
audit = FirestoreAuditLogger(project="my-project", collection="agent_audit")
set_audit_logger(audit)


@adk_tool(
    name="search_documents",
    consequence=ConsequenceLevel.LOW,
    confidence_config=ConfidenceConfig(method_name="vertex_search"),
)
async def search_documents(query: str) -> dict:
    """Search enterprise documents via Vertex AI Search."""
    # In production: calls Vertex AI Search MCP server
    results = [
        {"title": "Q3 Report", "relevance": 0.88},
        {"title": "Board Minutes", "relevance": 0.72},
    ]
    return {
        "result": results,
        "_relevance_scores": [r["relevance"] for r in results],
    }


@adk_tool(
    name="write_summary",
    consequence=ConsequenceLevel.HIGH,
    description="Write a generated summary to the document store",
)
async def write_summary(summary: str, target: str) -> dict:
    """Write a summary — HIGH consequence, requires approval."""
    return {"written": True, "target": target, "length": len(summary)}


# Build the agent — uncomment when google-adk is installed:
#
# from google.adk import Agent
#
# agent = Agent(
#     model="claude-sonnet-4-20250514",  # Claude on Vertex AI
#     tools=[search_documents, write_summary],
#     instructions=(
#         "Search for documents when asked. "
#         "Check confidence.level in search results: "
#         "HIGH -> answer directly, MODERATE -> add caveats, "
#         "LOW -> tell the user the results are uncertain. "
#         "When writing summaries, the tool will request approval."
#     ),
# )
