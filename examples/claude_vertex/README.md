# Claude on Vertex AI with Corrigible Tools

This example shows how to use corrigible-mcp-tools with Claude models
deployed on Vertex AI — the pattern Ivan covers in his Claude on Vertex
AI series.

## Setup

```bash
# Install dependencies
pip install corrigible-mcp-tools anthropic[vertex]

# Authenticate with Google Cloud
gcloud auth application-default login
```

## Architecture

```
Claude on Vertex AI (model)
    ↓ tool call
corrigible-mcp-tools (wrappers)
    ↓ enriched call
Vertex AI Search / BigQuery (data)
    ↑ results + confidence
Claude reads confidence.level
    → Routes response accordingly
```

## Key Pattern

The confidence signal is computed at the tool layer and communicated
through the tool description. Claude learns to use it because the
description tells it what the signal means:

```python
make_tool_definition(
    name="search_knowledge",
    description="Search the knowledge graph.",
    has_confidence=True,  # adds confidence instructions
)
```

## Connection to Ivan's Series

- **Session 1**: Setting up Claude on Vertex AI
- **Session 2**: Tool use and function calling
- **Session 3**: Deploying with ADK
- **Session 4 (this)**: Making tools trustworthy with corrigible patterns
