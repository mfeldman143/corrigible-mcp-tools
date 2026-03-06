
"""
Claude Agent SDK adapter for corrigible-mcp-tools.

Generates tool definitions with confidence-aware descriptions
so Claude understands how to interpret enriched responses.

Works with Claude on Vertex AI and the Anthropic API.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from corrigible_mcp.core import ConsequenceLevel


CONFIDENCE_INSTRUCTION = (
    "Response includes confidence.level (HIGH/MODERATE/LOW). "
    "HIGH: answer directly. "
    "MODERATE: include caveats about uncertainty. "
    "LOW: tell the user results are uncertain and suggest refinement."
)

CIRCUIT_BREAKER_INSTRUCTION = (
    "This tool may raise an error if it detects contradictory data. "
    "If that happens, do not retry — inform the user about the conflict."
)

CHECKPOINT_INSTRUCTION = (
    "This is a high-consequence action that requires approval. "
    "The tool will pause for human review before executing."
)


def make_tool_definition(
    name: str,
    description: str,
    input_schema: dict,
    *,
    has_confidence: bool = True,
    has_circuit_breaker: bool = False,
    consequence: ConsequenceLevel = ConsequenceLevel.LOW,
) -> dict:
    """
    Build a Claude-compatible tool definition with corrigible instructions
    embedded in the description.

    Usage:
        tools = [
            make_tool_definition(
                name="search_knowledge",
                description="Search the knowledge graph.",
                input_schema={"type": "object", "properties": {"query": {"type": "string"}}},
                has_confidence=True,
                has_circuit_breaker=True,
            )
        ]
    """
    parts = [description]

    if has_confidence:
        parts.append(CONFIDENCE_INSTRUCTION)
    if has_circuit_breaker:
        parts.append(CIRCUIT_BREAKER_INSTRUCTION)
    if consequence >= ConsequenceLevel.HIGH:
        parts.append(CHECKPOINT_INSTRUCTION)

    return {
        "name": name,
        "description": " ".join(parts),
        "input_schema": input_schema,
    }
