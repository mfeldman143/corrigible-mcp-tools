# ADK Integration Guide

How to use corrigible-mcp-tools with Google's Agent Development Kit (ADK).

## Installation

```bash
pip install corrigible-mcp-tools[adk]
```

## Quick Start

### Approach 1: `@adk_tool` Decorator

The fastest way to get started. Feels native to ADK users.

```python
from corrigible_mcp.integrations.adk import adk_tool
from corrigible_mcp.core import ConfidenceConfig, ConsequenceLevel

@adk_tool(
    name="search_documents",
    consequence=ConsequenceLevel.LOW,
    confidence_config=ConfidenceConfig(method_name="vertex_search"),
)
async def search_documents(query: str) -> dict:
    results = await vertex_search(query)
    return {
        "result": results,
        "_relevance_scores": [r["relevance"] for r in results],
    }

# Register with ADK agent
from google.adk import Agent

agent = Agent(
    model="gemini-2.5-flash",
    tools=[search_documents],
)
```

### Approach 2: `CorrigibleTool` Class

More control over configuration. Good for shared tool libraries.

```python
from corrigible_mcp.integrations.adk import CorrigibleTool

tool = CorrigibleTool(
    name="search_knowledge",
    func=my_search_function,
    consequence=ConsequenceLevel.LOW,
    confidence_config=ConfidenceConfig(
        method_name="vertex_search",
        high_threshold=0.8,
        min_results_for_high=3,
    ),
    description="Search the enterprise knowledge base",
)

agent = Agent(model="gemini-2.5-flash", tools=[tool])
```

## CorrigibleToolRouter

Confidence-aware tool dispatch. When a tool returns LOW confidence,
the router annotates the result with an advisory.

```python
from corrigible_mcp.integrations.adk import CorrigibleToolRouter

router = CorrigibleToolRouter(
    tools=[search_tool, classify_tool, write_tool],
    retry_on_low=True,
)

result = await router.dispatch("search_knowledge", query="revenue Q3")

if result.get("_router_advisory"):
    # LOW confidence — consider refining or escalating
    print(result["_router_advisory"])
```

## Consequence Levels

| Level | Behavior | Example |
|-------|----------|---------|
| `LOW` | Pass through. Confidence + audit only. | Search, read, summarize |
| `MEDIUM` | Log warning. Confidence + audit + circuit breaker. | Update metadata, stage changes |
| `HIGH` | Full checkpoint. Requires human approval. | Write to production, delete, external API |

## Audit Backend: Firestore

For ADK agents deployed to Vertex AI Agent Engine, Firestore is the
natural audit backend — it's already used for session state.

```python
from corrigible_mcp.backends.firestore import FirestoreAuditLogger
from corrigible_mcp.core.audit import set_audit_logger

audit = FirestoreAuditLogger(
    project="my-project",
    collection="agent_audit",
)
set_audit_logger(audit)
```

## Claude on Vertex AI

ADK supports Claude models via Vertex AI. The corrigible tools work
identically regardless of the underlying model.

```python
agent = Agent(
    model="claude-sonnet-4-20250514",  # Claude on Vertex AI
    tools=[search_documents, write_summary],
    instructions=(
        "Check confidence.level in search results: "
        "HIGH -> answer directly, MODERATE -> add caveats, "
        "LOW -> tell the user the results are uncertain."
    ),
)
```

## Deploying to Vertex AI Agent Engine

See [`examples/adk_agent/deploy.sh`](../examples/adk_agent/deploy.sh)
for a deployment script. The key steps:

1. Configure Firestore audit collection
2. Set up IAM service account with minimum permissions
3. Deploy agent via ADK CLI or Vertex AI SDK

## Full Example

See [`examples/adk_agent/`](../examples/adk_agent/) for a complete
ADK agent with corrigible tools, Firestore audit, and deployment script.

## Connection to Ivan's Claude on Vertex AI Series

- **Session 1-3**: Building and deploying ADK agents
- **Session 4**: Making them trustworthy with tool-layer intelligence
  - `@adk_tool` for native integration
  - Confidence-routed dispatch
  - Firestore audit trail
  - Model Armor + corrigible layered defense
