
"""
A2A integration: confidence propagation across agent boundaries.

When Agent A calls Agent B via A2A protocol, the response should
carry confidence metadata so Agent A can make informed decisions
about whether to trust Agent B's output.

Maps to A2A Agent Card extensions and task result metadata.

See docs/A2A_GUIDE.md for patterns and examples.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Optional


@dataclass
class A2AConfidenceMetadata:
    """
    Extension to A2A task result that carries confidence
    from the responding agent back to the requesting agent.

    Included in the A2A task response artifacts.
    """
    confidence_score: float
    confidence_level: str          # HIGH / MODERATE / LOW
    confidence_method: str         # how the confidence was computed
    confidence_basis: str          # human-readable explanation
    circuit_state: str = "CLOSED"  # circuit health of the responding agent
    tools_used: int = 0            # how many tool calls were made
    escalations: int = 0           # how many circuit breaker triggers


@dataclass
class A2AAgentCardExtension:
    """
    Extension to A2A Agent Card that advertises corrigibility capabilities.

    Other agents can discover:
      - Whether this agent provides confidence signals
      - What consequence levels it supports
      - Whether it supports circuit breaker halting
    """
    provides_confidence: bool = True
    supports_checkpoints: bool = True
    supports_circuit_breakers: bool = True
    max_consequence_level: str = "HIGH"
    audit_trail_available: bool = True


def wrap_a2a_response(task_result: dict, confidence_metadata: A2AConfidenceMetadata) -> dict:
    """
    Enriches an A2A task response with confidence metadata.

    The requesting agent reads this to decide:
      - Trust the result (HIGH) -> proceed
      - Treat with caveats (MODERATE) -> verify
      - Escalate (LOW) -> try another agent or ask human
    """
    return {
        **task_result,
        "metadata": {
            "corrigible": asdict(confidence_metadata),
        },
    }


def read_a2a_confidence(task_response: dict) -> Optional[A2AConfidenceMetadata]:
    """
    Extracts confidence metadata from an A2A task response.
    Returns None if the responding agent didn't include it.
    """
    meta = task_response.get("metadata", {}).get("corrigible")
    if not meta:
        return None
    return A2AConfidenceMetadata(**meta)
