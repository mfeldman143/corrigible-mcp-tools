# Corrigibility Patterns — A Practitioner's Guide

Each pattern follows: **Concept → Design → Implementation → Experiments to Try**

The goal isn't to prescribe. It's to explore what becomes possible
when MCP tools carry richer signals than just data.

---

## 1. Confidence Signals (`@with_confidence`)

### Concept

A vector search returns three results. How good are they?

Right now, most tools answer that question implicitly: "here are results."
The agent treats them as equally trustworthy whether the top relevance
score is 0.95 or 0.31. The agent doesn't know the difference because
the tool didn't communicate it.

Confidence signals make this explicit. The tool tells the agent: "Here
are results, and here's how much I'd trust them."

### Design

Every wrapped tool response includes a `ConfidenceSignal`:
```json
{
  "result": [...],
  "confidence": {
    "score": 0.73,
    "level": "MODERATE",
    "method": "bq_vector_search",
    "basis": "3 results, top relevance 0.91, reranked from 47 candidates",
    "elapsed_ms": 342.1,
    "result_count": 3,
    "top_relevance": 0.91
  }
}
```

`level` is the categorical signal (HIGH / MODERATE / LOW). `score` is
the continuous signal. Both are available — use whichever fits the
downstream routing.

### Implementation

The `@with_confidence` decorator computes confidence from observable
characteristics of the tool's output:

| Signal | Effect |
|--------|--------|
| Result count meets threshold | Boosts score |
| Strong relevance scores | Boosts score proportionally |
| Fallback method was used | Reduces score |
| High latency | Slight reduction (often correlates with sparse data) |
| Empty results | Score floors at 0.1 |

This is the default heuristic. **Tools can override it entirely** by
returning a `confidence` key in their result dict. Tool authors know their
domain — the decorator respects that expertise and passes custom signals
through untouched.

Special return keys the decorator consumes:
- `_relevance_scores: list[float]` — fed into confidence computation
- `_fallback_used: bool` — triggers the fallback adjustment

### Experiments to Try

**Confidence-routed pipelines.** Wire the confidence level into a
LangGraph conditional edge or ADK routing function. HIGH → respond.
MODERATE → respond with caveats. LOW → trigger a second retrieval pass
with a refined query. Observe how often the second pass improves results.

**Calibration tracking.** Log confidence scores alongside user feedback
(thumbs up/down, follow-up questions). Over time, you can see whether
MODERATE actually means moderate. If it doesn't, adjust the thresholds
in `ConfidenceConfig`. The signal gets better as you learn from it.

**Cross-tool comparison.** Apply `@with_confidence` to multiple tools
with different retrieval strategies (SQL lookup vs. vector search vs.
graph traversal). Compare confidence distributions. You might discover
that one method is systematically overconfident — useful information
for pipeline design.

---

## 2. Circuit Breakers (`@circuit_breaker`)

### Concept

An agent calls a tool. The tool finds something unexpected — two pieces
of data that contradict each other. What should happen next?

The default in most systems: the tool picks whichever result scores higher
and moves on. The contradiction is silently resolved. Nobody knows it
happened.

Circuit breakers offer an alternative: **pause and surface.** The tool
says "I found a conflict — here are both sides. What would you like to
do?" The orchestrator decides. Maybe it escalates to a human. Maybe it
logs and continues. The decision is made deliberately.

### Design

State machine: **CLOSED → OPEN → HALF_OPEN → CLOSED**
CLOSED:    Normal operation. Tool executes. Healthy.
OPEN:      Tool has encountered a significant issue.
Pauses execution. Surfaces context. Waits.
HALF_OPEN: Probing. Tries one call to see if the issue resolved.
Success → CLOSED. Failure → OPEN.

Three policies for what triggers the transition to OPEN:

| Policy | Trigger | Best For |
|--------|---------|----------|
| `FAILURE_COUNT` | N failures in a window | Flaky external APIs |
| `HALT_ON_CONTRADICTION` | Specific signal in result | Knowledge graph ingestion, data validation |
| `LATENCY_THRESHOLD` | Response time above limit | Performance-sensitive pipelines |

`HALT_ON_CONTRADICTION` is the interesting one for knowledge systems.
The tool inspects its own result, sees `classification == "CONTRADICTION_CANDIDATE"`,
and raises `CircuitOpenError` with the full conflict context attached.

### Implementation

Each decorated function gets independent state — one tool's circuit
opening doesn't affect others. On success, results are annotated with
circuit health:
```json
{"_circuit": {"state": "CLOSED", "failure_count": 0, "elapsed_ms": 124.3}}
```

The orchestrator can monitor this passively. No external state queries needed.

### Experiments to Try

**Contradiction surfacing in RAG.** Apply `HALT_ON_CONTRADICTION` to a
document ingestion pipeline. Feed it two articles that say opposite
things about the same topic. Watch the circuit breaker catch the conflict.
Explore what a good resolution workflow looks like — is it a human review
queue? An automated "hold both versions" strategy? A confidence-weighted
merge?

**Graceful degradation.** Apply `FAILURE_COUNT` to a tool that calls an
external API. Simulate intermittent failures. Observe how the HALF_OPEN
probe restores service after recovery. Tune `recovery_timeout_s` to
find the sweet spot between too-aggressive retries and too-conservative
waiting.

**Circuit health dashboards.** The `_circuit` annotation on every result
is a free monitoring signal. Aggregate it across tools over time. Which
tools trip their breakers most often? That's where to invest in reliability.

---

## 3. Audit Trails (`@audited`)

### Concept

Standard logging captures what happened. Input in, output out, time elapsed.

But the most interesting question after the fact is usually: **why did
the pipeline choose this path?** What alternatives were considered? What
would have happened if the query had been routed to a different stage?

Audit trails with alternatives capture the decision landscape, not just
the decision.

### Design

Every tool call produces an `AuditEntry`:

| Field | What It Captures |
|-------|-----------------|
| `entry_id` | Unique ID for tracing |
| `tool_name` | Which tool ran |
| `args_summary` | Sanitized input |
| `chosen_method` | The path that was taken |
| `choice_rationale` | Why this path was selected |
| `alternatives` | Paths NOT taken, each with a reason |
| `confidence_score` | From `@with_confidence` if composed |
| `circuit_state` | From `@circuit_breaker` if composed |
| `elapsed_ms` | Wall clock time |

The `alternatives` field is what makes this different from standard
logging. It captures the roads not traveled.

### Implementation

Tools communicate alternatives through underscore-prefixed keys in
their return dict:
```python
return {
    "result": ...,
    "_chosen_method": "stage_2_hybrid_vector",
    "_choice_rationale": "12 candidates above 0.7 threshold",
    "_alternatives": [
        {"method": "stage_1_sql", "reason_rejected": "query too complex for direct SQL"},
        {"method": "stage_3_llm", "reason_rejected": "vector search was sufficient"},
    ],
}
```

The decorator strips these before the result reaches the agent, logs the
full entry, and passes the clean result through. The agent never sees the
audit metadata — it's for operators and builders.

Two built-in backends:
- `InMemoryAuditLogger` — for development and testing
- `BigQueryAuditLogger` — for production (partitioned table, streaming insert)

### Experiments to Try

**Pipeline retrospectives.** Run a batch of queries through a multi-stage
pipeline with `@audited` on every tool. Review the audit trail. How often
does the pipeline choose stage 2 over stage 1? Why? Are the rejection
reasons consistent? This is how you learn what your pipeline is actually
doing vs. what you designed it to do.

**Cost optimization.** Include `estimated_cost` in the alternatives.
Over time, you can see how often the pipeline chose the expensive path
and whether the cheaper alternative would have been sufficient. Real data
for real optimization decisions.

**Onboarding documentation.** A well-populated audit trail is surprisingly
effective for teaching new team members how the pipeline works. "Here's
a real query. Here's what the pipeline considered. Here's what it chose
and why." More informative than any architecture diagram.

---

## 4. My Checkpoints (`@my_checkpoint`)

### Concept

Some decisions are too consequential for a fully automated pipeline.
Not because the automation is bad — because the stakes are high enough
that a second pair of eyes adds real value.

The question is: which decisions? My checkpoints answer this with
**consequence levels** — a simple, tunable signal that separates the
routine from the significant.

### Design

| Level | Behavior | Example |
|-------|----------|---------|
| `LOW` | Flows through. No interruption. | Read queries, reformatting, summarization |
| `MEDIUM` | Logs a note. Continues. | Reversible state changes, non-critical updates |
| `HIGH` | Pauses. Invites a human to review. Waits for a decision. | Production writes, external API calls with real-world effects |

On timeout, a configurable fallback activates:
- `"reject"` — the action doesn't proceed (safe default)
- `"approve"` — the action proceeds (for paths where delay is costlier than risk)
- `"raise"` — throws an exception for explicit handling

### Implementation

Pluggable handlers:

| Handler | Context |
|---------|---------|
| `ConsoleCheckpointHandler` | Local development. Terminal prompt. |
| `WebhookCheckpointHandler` | Production. Posts to Slack, PagerDuty, or a custom approval UI. Polls for response. |
| Custom | Implement `CheckpointHandler.request_approval()`. |

A powerful detail: reviewers can **modify inputs** through the checkpoint.
The `CheckpointDecision` includes a `modified_args` dict. If populated,
the tool executes with the reviewer's corrections. The checkpoint becomes
a collaborative gate — not just approve/reject, but improve.

### Experiments to Try

**Graduated autonomy.** Start a new pipeline with every tool at HIGH.
A human approves every action. As the team builds confidence, dial
individual tools down to MEDIUM, then LOW. Track which tools get
dialed down fastest — those are the ones the team trusts most. Track
which stay at HIGH longest — those are where the real complexity lives.

**Checkpoint analytics.** Log every checkpoint decision: approved,
rejected, modified, timed-out. Over time, the data tells a story. If
a tool is approved 99% of the time, maybe it should be MEDIUM. If a
tool's inputs get modified frequently, that's a signal the upstream
logic needs refinement.

**Team workflows.** Route different consequence levels to different
reviewers. MEDIUM → logs that the on-call engineer reviews weekly.
HIGH → Slack notification to the team lead. The checkpoint system
becomes lightweight workflow orchestration.

---

## Composing Patterns

The patterns are independent but designed to compose. When stacked,
they create a rich signal chain:
checkpoint gates the call
→ audit logs the decision landscape, blocked calls included
→ circuit_breaker monitors for conflicts
→ confidence annotates the result
→ your tool does the work

Each layer adds information without removing any. The result that
reaches the agent carries confidence. The audit trail carries alternatives.
The circuit breaker carries health. The checkpoint carries human judgment.

The `@corrigible` decorator applies all four in this order:
```python
@corrigible(
    consequence=ConsequenceLevel.HIGH,
    halt_on_contradiction=True,
    log_alternatives=True,
)
async def my_tool(...):
    ...
```

Start with one pattern. Add others as the value becomes clear.
There's no requirement to use all four on every tool.
