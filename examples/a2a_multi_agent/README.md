# A2A Multi-Agent Example: Confidence Propagation

Demonstrates confidence signals crossing agent boundaries via the A2A protocol.

## Architecture

```
┌─────────────────┐    A2A     ┌──────────────────┐
│ Synthesis Agent  │ --------> │  Research Agent   │
│                  │ <-------- │                   │
│ Reads confidence │  response │ Returns results + │
│ metadata from    │  with     │ A2AConfidence     │
│ response to      │  metadata │ Metadata          │
│ route decisions  │           │                   │
└─────────────────┘           └──────────────────┘
```

## How It Works

1. **Research Agent** uses `@adk_tool` with confidence config to search
2. Search results include `confidence.level` (HIGH/MODERATE/LOW)
3. Research agent wraps the A2A response with `A2AConfidenceMetadata`
4. **Synthesis Agent** reads confidence via `read_a2a_confidence()`
5. Routes based on confidence:
   - **HIGH** → Synthesize directly
   - **MODERATE** → Synthesize with caveats
   - **LOW** → Request re-search or escalate to human

## Agent Cards

See `agent_cards.json` for A2A Agent Card definitions with
`corrigible` extensions that advertise confidence capabilities.

## Running

```bash
# Install dependencies
pip install corrigible-mcp-tools[adk,a2a]

# Run research agent
python research_agent.py

# Run synthesis agent (connects to research agent via A2A)
python synthesis_agent.py
```

## Connection to Ivan's A2A Course

This example maps to the A2A course with Andrew Ng:
- **Session 1-2**: Agent discovery and delegation (Agent Cards)
- **Session 3**: Task execution and response handling
- **Extension**: Confidence propagation — the gap this fills

The key insight: A2A defines *how* agents communicate, but not
*what signals they should carry*. Confidence metadata fills that gap.
