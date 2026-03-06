
import pytest
from corrigible_mcp.integrations.a2a import (
    A2AConfidenceMetadata,
    A2AAgentCardExtension,
    wrap_a2a_response,
    read_a2a_confidence,
)


def test_wrap_a2a_response():
    task_result = {"status": "completed", "artifacts": [{"data": "test"}]}
    metadata = A2AConfidenceMetadata(
        confidence_score=0.85,
        confidence_level="HIGH",
        confidence_method="vector_search",
        confidence_basis="3 results, top relevance 0.92",
        tools_used=1,
    )
    wrapped = wrap_a2a_response(task_result, metadata)
    assert wrapped["status"] == "completed"
    assert "metadata" in wrapped
    assert wrapped["metadata"]["corrigible"]["confidence_score"] == 0.85
    assert wrapped["metadata"]["corrigible"]["confidence_level"] == "HIGH"


def test_read_a2a_confidence():
    response = {
        "status": "completed",
        "metadata": {
            "corrigible": {
                "confidence_score": 0.72,
                "confidence_level": "MODERATE",
                "confidence_method": "hybrid_search",
                "confidence_basis": "2 results",
                "circuit_state": "CLOSED",
                "tools_used": 2,
                "escalations": 0,
            }
        },
    }
    confidence = read_a2a_confidence(response)
    assert confidence is not None
    assert confidence.confidence_score == 0.72
    assert confidence.confidence_level == "MODERATE"
    assert confidence.tools_used == 2


def test_read_a2a_confidence_missing():
    response = {"status": "completed"}
    confidence = read_a2a_confidence(response)
    assert confidence is None


def test_agent_card_extension_defaults():
    ext = A2AAgentCardExtension()
    assert ext.provides_confidence is True
    assert ext.supports_checkpoints is True
    assert ext.max_consequence_level == "HIGH"


def test_roundtrip():
    """Wrap and read should produce the same metadata."""
    original = A2AConfidenceMetadata(
        confidence_score=0.91,
        confidence_level="HIGH",
        confidence_method="exact_match",
        confidence_basis="direct lookup",
        circuit_state="CLOSED",
        tools_used=1,
        escalations=0,
    )
    wrapped = wrap_a2a_response({"status": "ok"}, original)
    recovered = read_a2a_confidence(wrapped)
    assert recovered.confidence_score == original.confidence_score
    assert recovered.confidence_level == original.confidence_level
    assert recovered.confidence_method == original.confidence_method
