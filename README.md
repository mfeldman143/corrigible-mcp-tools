# corrigible-mcp-tools

Smart wrappers for MCP tools.
When the tools do the thinking, the agents can be simple.

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

---

## What This Is

MCP unlocked something remarkable: agents that can reach into databases,
APIs, and infrastructure through a single universal protocol. 97 million
monthly SDK downloads. Every major provider on board. The tooling has
never been better.

**corrigible-mcp-tools** explores the next question: what happens when
the tools themselves become smarter about how they communicate?

![Architecture Overview](GeminiDiagram.png)

Four wrapper patterns that give MCP tools a richer vocabulary:

| Pattern | Decorator | What It Adds |
|---------|-----------|-------------|
| **Confidence Signals** | `@with_confidence` | Tools tell the agent *how much* to trust the result — not just the result itself. |
| **Circuit Breakers** | `@circuit_breaker` | Tools can say "I found something interesting — a conflict. Pausing so we can look at it together." |
| **Audit Trails** | `@audited` | Tools remember the paths they considered, not just the path they took. |
| **My Checkpoints** | `@my_checkpoint` | Tools know when a decision is big enough to invite a human into the loop. |

The idea is simple: push intelligence to the tool boundary. Let the
tools carry context. Let the agents stay clean and composable.

## Quick Start
```bash
pip install corrigible-mcp-tools

# With BigQuery or LangGraph support:
pip install corrigible-mcp-tools[bigquery]
pip install corrigible-mcp-tools[all]
```

### A search tool that communicates confidence
```python
from corrigible_mcp import with_confidence

@with_confidence
async def search_propositions(query: str) -> list[dict]:
    return await bq_vector_search(query, "rag_dataset")

result = await search_propositions("MCP tool patterns")
# result["result"]     → the data
# result["confidence"] → {"score": 0.73, "level": "MODERATE", ...}
```

The downstream agent can now make a better decision: HIGH confidence →
respond directly. MODERATE → add caveats. LOW → search again or ask
for help. The tool provided the signal. The agent used it.

### A classifier that knows when to pause
```python
from corrigible_mcp import circuit_breaker, EscalationPolicy

@circuit_breaker(policy=EscalationPolicy.HALT_ON_CONTRADICTION)
async def classify_proposition(prop: str) -> dict:
    ...
    return {"classification": "CONTRADICTION_CANDIDATE", ...}

# → raises CircuitOpenError with full context
# → the orchestrator decides what to do next
```

Two propositions conflict. Instead of silently picking a winner, the
tool surfaces the conflict. The orchestrator — LangGraph, ADK, whatever
is driving the pipeline — gets to decide. Maybe it escalates. Maybe it
logs and continues. The point is: the choice was made deliberately, not
by default.

### An audit trail that captures the road not taken
```python
from corrigible_mcp import audited

@audited(log_alternatives=True)
async def route_query(query: str, stage: int) -> dict:
    return {
        "result": ...,
        "_chosen_method": "stage_2_hybrid_vector",
        "_choice_rationale": "12 candidates above threshold",
        "_alternatives": [
            {"method": "stage_1_sql", "reason_rejected": "query too complex"},
        ],
    }
```

After the fact, someone can look at the audit trail and understand not
just *what* the pipeline did, but *what it considered and why it chose
this path.* Useful for debugging. Even more useful for learning how
to build better pipelines.

### A write tool that invites collaboration
```python
from corrigible_mcp import my_checkpoint, ConsequenceLevel

@my_checkpoint(level=ConsequenceLevel.HIGH, fallback="reject")
async def write_to_graph(propositions: list[dict]) -> dict:
    ...
```

Big decision? The tool pauses and asks. Small decision? It flows through.
The threshold is configurable. The human isn't a bottleneck — they're
a collaborator at the moments that matter most.

### All four at once
```python
from corrigible_mcp import corrigible, ConsequenceLevel

@corrigible(
    consequence=ConsequenceLevel.HIGH,
    halt_on_contradiction=True,
    log_alternatives=True,
)
async def ingest_document(doc: str) -> dict:
    ...
```

## What You Can Build With This

These patterns are building blocks. Some things people have explored:

- **Confidence-routed RAG pipelines.** HIGH confidence → direct answer.
  LOW confidence → trigger a second retrieval pass or ask the user to
  refine the question. The pipeline self-adjusts without prompt engineering.

- **Knowledge graphs that evolve carefully.** New data arrives. The circuit
  breaker detects that it contradicts existing knowledge. Instead of
  overwriting, the system surfaces both versions and lets a curator decide.
  The graph gets *more accurate over time*, not just bigger.

- **Autonomous overnight pipelines with audit trails.** A document
  ingestion pipeline runs 24/7. Every decision is logged with alternatives.
  Monday morning, the team reviews the audit trail for anything surprising.
  No babysitting, full visibility.

- **Graduated autonomy.** Start with every tool at ConsequenceLevel.HIGH
  (human approves everything). As trust builds, dial individual tools
  down to MEDIUM or LOW. The system earns its autonomy incrementally.

## Integration

Works with any MCP tool. Tested against:

- **MCP Toolbox for Databases** — wrap tools defined in `tools.yaml`
- **Google ADK** — agent tool decorators
- **LangGraph** — `CircuitOpenError` becomes a graph routing signal
- **Claude Agent SDK** — tool definitions with enriched metadata

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for integration
guides and code examples for each framework.

## Examples

| File | What It Explores |
|------|-----------------|
| [`examples/bigquery_tool.py`](examples/bigquery_tool.py) | All four patterns on a BigQuery RAG tool |
| [`examples/tools.yaml`](examples/tools.yaml) | MCP Toolbox configuration |
| [`examples/langgraph_pipeline.py`](examples/langgraph_pipeline.py) | Confidence-based routing and circuit breaker escalation in a graph |

## Docs

| Doc | What's Inside |
|-----|--------------|
| [PATTERNS.md](docs/PATTERNS.md) | Deep dive on each pattern: concept, design, implementation, experiments to try |
| [WHY.md](docs/WHY.md) | The thinking behind tool-layer intelligence — and where it might go next |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Stack diagrams, framework integrations, deployment patterns |

## Contributing

This is early-stage and exploratory. Contributions, experiments, and
new pattern ideas are all welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

If you try these patterns in your own MCP tools and learn something
interesting, open an issue and share what you found. The best insights
come from production.

## Acknowledgments

The thinking behind these patterns was shaped by many conversations
and resources. Special thanks to:

- **Romin Irani** ([@iromin](https://github.com/iromin)) — his
  [Google MCP Servers Tutorial Series](https://medium.com/google-cloud/google-mcp-servers-tutorial-series-3f48dd21e99f)
  is the best practitioner walkthrough of MCP tooling available,
  and his defense-in-depth security guide directly informed the
  layered architecture in this project.

## License

Apache 2.0 — see [LICENSE](LICENSE).
