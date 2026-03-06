# A2A Integration Guide

Confidence propagation across agent boundaries via the A2A protocol.

## The Problem

A2A defines how agents discover and delegate to each other. But when
Agent A delegates to Agent B, confidence signals don't propagate across
the boundary. Agent A receives results but has no structured way to know
how much to trust them.

## The Solution

`corrigible_mcp.integrations.a2a` provides:

- **A2AConfidenceMetadata**: Structured confidence data in A2A responses
- **A2AAgentCardExtension**: Advertise corrigibility in Agent Cards
- **wrap_a2a_response()**: Enrich A2A task results with confidence
- **read_a2a_confidence()**: Extract confidence from A2A responses

## A2AConfidenceMetadata

```python
from corrigible_mcp.integrations.a2a import A2AConfidenceMetadata

metadata = A2AConfidenceMetadata(
    confidence_score=0.85,
    confidence_level="HIGH",       # HIGH / MODERATE / LOW
    confidence_method="vertex_search",
    confidence_basis="3 results, top relevance 0.92",
    circuit_state="CLOSED",        # circuit health
    tools_used=1,                  # tool calls made
    escalations=0,                 # circuit breaker triggers
)
```

## Wrapping A2A Responses

The responding agent enriches its task response:

```python
from corrigible_mcp.integrations.a2a import wrap_a2a_response

task_result = {
    "status": "completed",
    "artifacts": [{"type": "research", "data": results}],
}

enriched = wrap_a2a_response(task_result, metadata)
# enriched["metadata"]["corrigible"] contains the confidence data
```

## Reading A2A Confidence

The requesting agent extracts confidence:

```python
from corrigible_mcp.integrations.a2a import read_a2a_confidence

confidence = read_a2a_confidence(a2a_response)

if confidence is None:
    # Agent didn't include confidence — treat as unknown
    escalate()

elif confidence.confidence_level == "HIGH":
    synthesize(a2a_response)

elif confidence.confidence_level == "MODERATE":
    synthesize_with_caveats(a2a_response)

else:  # LOW
    if confidence.escalations > 0:
        escalate_to_human()
    else:
        request_re_search()
```

## Agent Card Extensions

Advertise corrigibility capabilities so other agents know what to expect:

```python
from corrigible_mcp.integrations.a2a import A2AAgentCardExtension

extension = A2AAgentCardExtension(
    provides_confidence=True,
    supports_checkpoints=False,      # read-only agent
    supports_circuit_breakers=True,
    max_consequence_level="LOW",
    audit_trail_available=True,
)
```

In the Agent Card JSON:

```json
{
  "name": "research-agent",
  "extensions": {
    "corrigible": {
      "provides_confidence": true,
      "supports_circuit_breakers": true,
      "max_consequence_level": "LOW"
    }
  }
}
```

## Multi-Agent Patterns

### Sequential: Research -> Synthesis

```
Research Agent                    Synthesis Agent
     │                                │
     │  search with @adk_tool         │
     │  (confidence signals)          │
     │                                │
     │◄── A2A task request ───────────│
     │                                │
     │  wrap_a2a_response()           │
     │── A2A response + metadata ────►│
     │                                │
     │                    read_a2a_confidence()
     │                    route based on level
```

### Hierarchical: Coordinator -> Specialists

```
                 Coordinator
                 /    |    \
          Research  Classify  Write
          (LOW)    (MEDIUM)  (HIGH)

Coordinator reads confidence from each specialist.
LOW confidence from Research → retry or escalate.
Contradiction from Classify → halt pipeline.
HIGH consequence Write → checkpoint first.
```

## Full Example

See [`examples/a2a_multi_agent/`](../examples/a2a_multi_agent/) for:
- `research_agent.py`: Agent that returns results with confidence
- `synthesis_agent.py`: Agent that routes based on confidence
- `agent_cards.json`: Agent Card definitions with corrigible extensions

## Connection to Ivan's A2A Course

This integration maps to the A2A course with Andrew Ng:

| Course Topic | corrigible-mcp-tools Feature |
|-------------|------------------------------|
| Agent discovery (Agent Cards) | `A2AAgentCardExtension` |
| Task delegation | `wrap_a2a_response()` with confidence |
| Response handling | `read_a2a_confidence()` for routing |
| Multi-agent workflows | Confidence propagation across boundaries |

The key insight: A2A defines *how* agents communicate, but not *what
signals they should carry*. Confidence metadata fills that gap.
