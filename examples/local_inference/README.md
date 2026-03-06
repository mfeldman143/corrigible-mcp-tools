# Local Inference with Corrigible Tools

Corrigible patterns are model-agnostic. The same wrappers work with:
- Cloud models (Claude on Vertex AI, Gemini)
- Open models (Gemma, LFM2)
- Local inference (ollama, vLLM, llama.cpp)

## Key Insight

Corrigibility is a **tool-layer** concern, not a **model-layer** concern.

The confidence signal is computed from the tool's result characteristics
(result count, relevance scores, latency) — not from the model's
internal certainty. This means:

- A local Gemma model gets the same confidence signals as Claude
- Circuit breakers catch contradictions from any model
- Audit trails capture provenance regardless of inference location

## Usage with Ivan's llmfit

```python
# llmfit fine-tuned model + corrigible tools
from corrigible_mcp import with_confidence, ConfidenceConfig

@with_confidence(config=ConfidenceConfig(method_name="llmfit_custom"))
async def search_with_fine_tuned_model(query: str) -> dict:
    # Use llmfit-tuned model for embeddings
    embeddings = llmfit_model.encode(query)
    results = vector_store.search(embeddings, limit=10)
    return {
        "result": results,
        "_relevance_scores": [r.score for r in results],
    }
```

## Privacy / LocalCowork

In local-first deployments, all inference and audit data stays on-device.
The `InMemoryAuditLogger` or a local SQLite backend keeps the audit trail
without sending data to the cloud.
