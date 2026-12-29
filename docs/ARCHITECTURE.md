# Architecture Guide

## Where the Wrappers Sit

```text
┌─────────────────────────────────────────────────┐
│                  Agent / LLM                     │
│         (Claude, Gemini, Qwen, etc.)             │
└────────────────────┬────────────────────────────┘
                     │ tool call
                     ▼
┌─────────────────────────────────────────────────┐
│              Orchestrator Layer                   │
│     (LangGraph / ADK / Claude Agent SDK)         │
│                                                   │
│  Reads confidence.level → routes accordingly     │
│  Catches CircuitOpenError → branches to review   │
└────────────────────┬────────────────────────────┘
                     │ invokes decorated tool
                     ▼
┌─────────────────────────────────────────────────┐
│          corrigible-mcp-tools wrappers           │
│                                                   │
│  ┌─────────────┐  Invites human on big decisions │
│  │ checkpoint   │                                 │
│  └──────┬──────┘                                  │
│  ┌──────▼──────┐  Remembers alternatives           │
│  │ audit        │                                 │
│  └──────┬──────┘                                  │
│  ┌──────▼──────┐  Surfaces conflicts              │
│  │ circuit_brk  │                                 │
│  └──────┬──────┘                                  │
│  ┌──────▼──────┐  Communicates confidence          │
│  │ confidence   │                                 │
│  └──────┬──────┘                                  │
│         ▼                                         │
│  ┌─────────────┐                                  │
│  │  Your Tool   │  The actual BQ query / API call │
│  └─────────────┘                                  │
└────────────────────┬────────────────────────────┘
                     │ query / mutation
                     ▼
┌─────────────────────────────────────────────────┐
│              Data Layer                           │
│  BigQuery · Firestore · Cloud Run · GKE · APIs   │
│           (via MCP Toolbox / MCP servers)         │
└─────────────────────────────────────────────────┘
```

Each layer adds information. Nothing is removed. The result that reaches
the agent is richer than what the raw tool produced.

## Integration: MCP Toolbox for Databases

MCP Toolbox defines tools in `tools.yaml` and exposes them as an MCP
server. The corrigible wrappers sit between the Toolbox and the agent —
a thin enrichment layer.

```python
from toolbox_sdk import ToolboxClient
from corrigible_mcp import with_confidence, audited

client = ToolboxClient("http://127.0.0.1:5000")

@audited(log_alternatives=True)
@with_confidence
async def search_propositions(query: str, limit: int = 10) -> dict:
    """Wraps the search-propositions Toolbox tool with confidence + audit."""
    result = await client.call_tool(
        "search-propositions",
        {"query": query, "limit": limit},
    )
    if isinstance(result, list):
        scores = [r.get("confidence_score", 0.5) for r in result]
        return {"result": result, "_relevance_scores": scores}
    return result
```

The `tools.yaml` handles BigQuery connections and SQL. The wrapper
handles enrichment. Clean separation.

## Integration: LangGraph

LangGraph pipelines use conditional edges for routing. Confidence
levels and `CircuitOpenError` map naturally to edge conditions.

```python
from langgraph.graph import StateGraph, END
from corrigible_mcp.circuit_breaker import CircuitOpenError

async def search_node(state: RAGState) -> RAGState:
    result = await search_propositions(state.query)
    state.confidence = result["confidence"]["level"]
    state.results = result["result"]
    return state

async def classify_node(state: RAGState) -> RAGState:
    try:
        await classify_proposition(state.results)
        return state
    except CircuitOpenError as e:
        state.needs_review = True
        state.conflict_context = e.conflict_data
        return state

def route_after_classify(state: RAGState):
    if state.needs_review:
        return "review"
    if state.confidence == "LOW":
        return "refine"
    return "respond"

graph = StateGraph(RAGState)
graph.add_node("search", search_node)
graph.add_node("classify", classify_node)
graph.add_node("respond", respond_node)
graph.add_node("refine", refine_node)
graph.add_node("review", review_node)

graph.set_entry_point("search")
graph.add_edge("search", "classify")
graph.add_conditional_edges("classify", route_after_classify, {
    "respond": "respond",
    "refine": "refine",
    "review": "review",
})
graph.add_edge("respond", END)
graph.add_edge("refine", END)
graph.add_edge("review", END)
```

The insight: `CircuitOpenError` isn't a failure. It's information.
The graph treats it as a routing signal. The pipeline branches to a
review path, not an error handler.

## Integration: Google ADK

ADK agents define tools as Python functions. Decorators apply directly.

```python
from google.adk import Agent
from corrigible_mcp import corrigible, ConsequenceLevel

@corrigible(consequence=ConsequenceLevel.HIGH, halt_on_contradiction=True)
async def ingest_document(doc: str, source: str) -> dict:
    ...

# gemini-3.1-flash-lite-preview became available as a preview model in March 2026
agent = Agent(
    model="gemini-3.1-flash-lite-preview",
    tools=[ingest_document],
)
```

ADK handles registration. The wrappers handle enrichment. The agent sees
a tool that sometimes returns extra metadata and sometimes raises
exceptions — both standard behaviors that ADK agents handle natively.

## Integration: Claude Agent SDK

Include confidence semantics in the tool description so Claude knows
how to interpret the enriched responses:

```python
tools = [
    {
        "name": "search_knowledge",
        "description": "Search the knowledge graph. Response includes "
                       "confidence.level (HIGH/MODERATE/LOW). Consider "
                       "using LOW-confidence results with appropriate "
                       "caveats or triggering a refinement search.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    }
]
```

The confidence signal is computed at the tool layer and communicated
through the tool description. The model learns to use it because the
description tells it what the signal means.

## Layered Architecture

The layered model here builds on patterns explored in Romin Irani's
[Securing AI Agents: A Defense-in-Depth Guide](https://medium.com/google-cloud/securing-ai-agents-when-using-google-managed-mcp-servers-a-defense-in-depth-guide-6575f4e62f29),
which demonstrates why infrastructure-level constraints (IAM) complement
application-level intelligence (tool wrappers).

A useful mental model for where different types of intelligence live:

```text
┌──────────────────────────────────┐
│  Agent Guidance: System Prompts  │  suggestions · intent
├──────────────────────────────────┤
│  Content Defense: Model Armor    │  prompt injection · content policy
├──────────────────────────────────┤
│  Tool Intelligence: corrigible   │  confidence · circuit breakers ·
│  -mcp-tools                      │  audit · checkpoints
├──────────────────────────────────┤
│  Infrastructure: IAM Service     │  un-bypassable · permissions
│  Accounts                        │
└──────────────────────────────────┘
```

Four layers, each with a different character:

- **Infrastructure** (IAM) is structural — it defines what's possible.
  Un-bypassable. The foundation.
- **Tool Intelligence** (corrigible-mcp-tools) is evidential — it
  communicates what's observed. Confidence, contradictions, provenance.
- **Content Defense** (Model Armor) is protective — it screens GenAI
  I/O for prompt injection and content policy violations. Sits between
  the tool layer and the agent's reasoning.
- **Agent Guidance** (prompts) is intentional — it shapes behavior
  through suggestions and instructions.

All four contribute. They're strongest in combination. See
[`integrations/model_armor.py`](../src/corrigible_mcp/integrations/model_armor.py)
for composing Model Armor with corrigible wrappers.

### Defense-in-Depth Composition

```python
@with_model_armor_check(armor_client,    # Content layer (Model Armor)
                        template_name=TEMPLATE)
@my_checkpoint(level=HIGH)               # Human gate
@audited(log_alternatives=True)          # Provenance
@circuit_breaker(HALT_ON_CONTRADICTION)  # Conflict detection
@with_confidence                         # Uncertainty signal
async def my_tool(...):                  # Tool execution
    ...                                  # IAM enforces at infra level
```

## Performance

| Wrapper | Overhead per Call | Notes |
|---------|------------------|-------|
| `@with_confidence` | ~0.1ms | Computation on existing data |
| `@circuit_breaker` | ~0.05ms | State check + annotation |
| `@audited` (in-memory) | ~0.1ms | List append |
| `@audited` (BigQuery) | ~50–200ms | Streaming insert. Use async fire-and-forget for latency-sensitive paths. |
| `@my_checkpoint` (LOW) | ~0ms | Passthrough |
| `@my_checkpoint` (HIGH) | Blocks until decision | Intentional. This is the value. |
| `@corrigible` (all four) | ~0.3ms + audit backend | Dominated by the audit write |

For context: a typical BigQuery query takes 100–500ms. A typical LLM
call takes 500–5000ms. The wrapper overhead is noise in comparison.

## Deployment on Cloud Run

A clean production topology:

```text
Cloud Run Service A: MCP Toolbox for Databases
        ↕ MCP protocol (Streamable HTTP)
Cloud Run Service B: Agent + corrigible wrappers
        ↕ HTTPS
Cloud Run Service C: Approval webhook (optional, for human checkpoints)
```

Each service gets its own IAM service account with the minimum roles
needed. Service B (the agent) gets read access to the data and write
access to the audit table. Separation at the infrastructure level
complements separation at the application level.

For the `BigQueryAuditLogger`, a dedicated audit dataset keeps
operational logs cleanly separated from production data.

## Security: Defense-in-Depth with Tool Intelligence

Romin Irani's [Securing AI Agents](https://medium.com/google-cloud/securing-ai-agents-when-using-google-managed-mcp-servers-a-defense-in-depth-guide-6575f4e62f29)
guide identifies a critical problem: the "helpful agent" that bypasses
UI-level restrictions using shell commands or creative tool chaining.
His three-layer security strategy provides the structural foundation:

| Layer | Mechanism | What It Prevents |
|-------|-----------|-----------------|
| **1. Tool Filtering** | `excludeTools` in config | Agent seeing tools it shouldn't call |
| **2. OAuth Scopes** | Scoped credentials | Broad unauthorized access (with caveats — scopes are coarse) |
| **3. IAM Service Accounts** | GCP IAM roles per service | The un-bypassable authority. Infrastructure-level enforcement. |

These three layers define **what the agent can do.** They're structural
constraints — the floor beneath everything.

corrigible-mcp-tools adds a fourth dimension: **how the agent does what
it's allowed to do.** Even with perfect IAM, an authorized write to a
production table can still be wrong. A query that returns contradictory
data can still be silently resolved. A pipeline that makes 200 decisions
overnight can still be opaque.

Here's how each pattern in the codebase maps to a specific security gap
that IAM alone can't address:

| Security Gap | Pattern | Code | What It Does |
|-------------|---------|------|-------------|
| Authorized but wrong writes | `@my_checkpoint` | [`checkpoint.py`](../src/corrigible_mcp/checkpoint.py) | `ConsequenceLevel.HIGH` pauses for human review before production writes |
| Silent contradiction resolution | `@circuit_breaker` | [`circuit_breaker.py`](../src/corrigible_mcp/circuit_breaker.py) | `HALT_ON_CONTRADICTION` surfaces conflicts instead of auto-resolving |
| Opaque overnight decisions | `@audited` | [`audit.py`](../src/corrigible_mcp/audit.py) | Logs alternatives considered, not just the path taken |
| Overconfident results | `@with_confidence` | [`confidence.py`](../src/corrigible_mcp/confidence.py) | Signals when evidence is sparse so the agent adjusts behavior |

In practice, this looks like:

```python
# IAM says: "You may write to the propositions table."
# checkpoint says: "But let's have a human confirm first."
@my_checkpoint(level=ConsequenceLevel.HIGH, fallback="reject")
@audited(log_alternatives=True)
async def write_to_knowledge_graph(propositions: list[dict]) -> dict:
    ...

# IAM says: "You may read this data."
# circuit_breaker says: "I found conflicting data — halting."
@circuit_breaker(policy=EscalationPolicy.HALT_ON_CONTRADICTION)
async def classify_proposition(incoming: str) -> dict:
    ...

# IAM says: "You may query BigQuery."
# confidence says: "I got results, but only 0.31 relevance — treat with caution."
@with_confidence(config=ConfidenceConfig(method_name="bq_vector_search"))
async def search_propositions(query: str) -> dict:
    ...
```

The layers compose. IAM prevents unauthorized actions. Tool intelligence
ensures authorized actions are taken thoughtfully. See
[`examples/bigquery_tool.py`](../examples/bigquery_tool.py) for all
four patterns working together on a production-style BigQuery tool.
