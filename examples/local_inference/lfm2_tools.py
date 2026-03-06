
"""
Local inference with corrigible tools — LFM2 / Gemma tool dispatch.

Demonstrates corrigible patterns with open/local models:
  - Confidence signals work the same regardless of model
  - Circuit breakers catch contradictions from any model
  - Audit trails capture provenance from local inference

The insight: corrigibility is a tool-layer concern, not a model-layer
concern. The same wrappers work whether the model is Claude on Vertex,
Gemini, Gemma running locally, or LFM2.
"""

from corrigible_mcp.core import (
    with_confidence, circuit_breaker, audited,
    ConfidenceConfig, EscalationPolicy,
)


@audited(log_alternatives=True)
@with_confidence(config=ConfidenceConfig(method_name="local_embedding_search"))
async def local_search(query: str, model: str = "gemma-2b") -> dict:
    """
    Search using locally-hosted embeddings.

    The confidence signal captures that local models may have
    lower coverage than cloud-hosted alternatives.
    """
    # In production: use a local embedding model (Gemma, LFM2, etc.)
    # to compute query embeddings and search a local vector store.
    results = [
        {"id": "local_1", "text": "Local result", "relevance": 0.72},
    ]
    return {
        "result": results,
        "_relevance_scores": [r["relevance"] for r in results],
        "_alternatives": [
            {"method": "cloud_vertex_search", "reason_rejected": "offline / privacy mode"},
            {"method": "full_llm_synthesis", "reason_rejected": "local model only"},
        ],
        "_chosen_method": f"local_embedding_search ({model})",
        "_choice_rationale": "running in local/privacy mode, cloud unavailable",
    }


@circuit_breaker(policy=EscalationPolicy.HALT_ON_CONTRADICTION)
@with_confidence
async def local_classify(text: str, model: str = "gemma-2b") -> dict:
    """
    Classify text using a local model.

    Circuit breaker catches contradictions even from local models —
    the same safety patterns apply regardless of where inference runs.
    """
    # Simulated classification
    return {
        "classification": "INFORMATIONAL",
        "model_used": model,
        "result": {"category": "informational", "text": text[:100]},
    }
