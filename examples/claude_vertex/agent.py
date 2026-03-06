
"""
Claude on Vertex AI with corrigible tools.

Demonstrates using Claude models via Vertex AI with corrigible
tool wrappers — the pattern Ivan covers in his Claude on Vertex
AI series.

This example:
  - Uses Claude on Vertex AI as the model
  - Wraps tools with confidence signals
  - Includes confidence-aware instructions in the system prompt
  - Uses Firestore for audit trail (matches Vertex AI patterns)
"""

from corrigible_mcp.core import (
    with_confidence, audited, circuit_breaker,
    ConfidenceConfig, EscalationPolicy,
)
from corrigible_mcp.integrations.claude_sdk import make_tool_definition


# --- Tool Definitions for Claude ---

@audited(log_alternatives=True)
@with_confidence(config=ConfidenceConfig(method_name="vertex_search"))
async def search_knowledge(query: str) -> dict:
    """Search the knowledge graph via Vertex AI Search."""
    results = [
        {"id": "1", "text": "Claude 3.5 Sonnet available on Vertex AI", "relevance": 0.95},
        {"id": "2", "text": "Vertex AI supports custom model deployment", "relevance": 0.82},
    ]
    return {
        "result": results,
        "_relevance_scores": [r["relevance"] for r in results],
        "_alternatives": [
            {"method": "direct_sql", "reason_rejected": "query is semantic, not structured"},
        ],
        "_chosen_method": "vertex_vector_search",
        "_choice_rationale": "semantic query best served by vector search",
    }


@circuit_breaker(policy=EscalationPolicy.HALT_ON_CONTRADICTION)
@with_confidence
async def verify_claim(claim: str, context: str) -> dict:
    """Verify a claim against the knowledge graph."""
    return {
        "classification": "SUPPORTED",
        "evidence": [context],
        "result": {"verified": True, "claim": claim},
    }


# --- Claude Tool Schema (for Anthropic API / Vertex AI) ---

TOOLS = [
    make_tool_definition(
        name="search_knowledge",
        description="Search the enterprise knowledge graph.",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "The search query"},
            },
            "required": ["query"],
        },
        has_confidence=True,
        has_circuit_breaker=False,
    ),
    make_tool_definition(
        name="verify_claim",
        description="Verify a claim against the knowledge graph.",
        input_schema={
            "type": "object",
            "properties": {
                "claim": {"type": "string", "description": "The claim to verify"},
                "context": {"type": "string", "description": "Supporting context"},
            },
            "required": ["claim", "context"],
        },
        has_confidence=True,
        has_circuit_breaker=True,
    ),
]


# --- System Prompt ---

SYSTEM_PROMPT = """You are a knowledge assistant powered by Claude on Vertex AI.

When using search_knowledge:
- Check confidence.level in the response
- HIGH: Answer directly from the results
- MODERATE: Answer but note uncertainty
- LOW: Tell the user the results are uncertain

When using verify_claim:
- If the tool raises an error about contradictions, do NOT retry
- Inform the user about the conflict and suggest human review

Always cite your sources from the search results."""


# Usage with Anthropic Python SDK on Vertex AI:
#
# import anthropic
#
# client = anthropic.AnthropicVertex(
#     region="us-east5",
#     project_id="my-project",
# )
#
# response = client.messages.create(
#     model="claude-sonnet-4-20250514",
#     max_tokens=1024,
#     system=SYSTEM_PROMPT,
#     tools=TOOLS,
#     messages=[{"role": "user", "content": "What models are available on Vertex AI?"}],
# )
