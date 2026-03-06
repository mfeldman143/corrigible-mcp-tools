
"""
Example: LangGraph pipeline with corrigible MCP tools.

Demonstrates:
    - CircuitOpenError caught as a graph state transition
    - Confidence-based routing (HIGH → respond, LOW → escalate)
    - Audit trail flows through the graph
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Literal

# --- Graph state ---

@dataclass
class RAGState:
    """State that flows through the LangGraph pipeline."""
    query: str = ""
    stage: int = -1
    results: list[dict] = field(default_factory=list)
    confidence_level: str = ""
    confidence_score: float = 0.0
    halted: bool = False
    halt_reason: str = ""
    conflict_data: Any = None
    response: str = ""
    error: str = ""


# --- Node functions ---

async def route_query(state: RAGState) -> RAGState:
    """Determine which cascade stage handles this query."""
    # In production: calls get-query-cascade-stage MCP tool
    # Simulated routing logic
    if len(state.query.split()) <= 3:
        state.stage = 1   # simple → SQL/GQL
    else:
        state.stage = 2   # complex → hybrid vector
    return state


async def search_with_confidence(state: RAGState) -> RAGState:
    """Execute search and annotate with confidence."""
    from corrigible_mcp import with_confidence, ConfidenceConfig

    @with_confidence(config=ConfidenceConfig(method_name=f"stage_{state.stage}"))
    async def _search(q: str) -> list[dict]:
        # Simulated search results
        return [
            {"text": "MCP enables tool integration", "relevance": 0.91},
            {"text": "Agents orchestrate tool chains", "relevance": 0.84},
        ]

    result = await _search(state.query)
    state.results = result["result"]
    state.confidence_level = result["confidence"]["level"]
    state.confidence_score = result["confidence"]["score"]
    return state


async def check_contradictions(state: RAGState) -> RAGState:
    """Run novelty detection. Halt on contradiction."""
    from corrigible_mcp.circuit_breaker import (
        circuit_breaker, EscalationPolicy, CircuitOpenError,
    )

    @circuit_breaker(policy=EscalationPolicy.HALT_ON_CONTRADICTION)
    async def _classify(results: list[dict]) -> dict:
        # Simulated: no contradictions found
        return {"classification": "COMPATIBLE", "checked": len(results)}

    try:
        await _classify(state.results)
    except CircuitOpenError as e:
        state.halted = True
        state.halt_reason = e.reason
        state.conflict_data = e.conflict_data
    return state


async def synthesize_response(state: RAGState) -> RAGState:
    """Generate final response from search results."""
    state.response = (
        f"Found {len(state.results)} relevant propositions "
        f"(confidence: {state.confidence_level}, {state.confidence_score:.2f}). "
        f"Stage {state.stage} search."
    )
    return state


async def escalate_to_human(state: RAGState) -> RAGState:
    """Route to human when confidence is too low or contradiction detected."""
    state.response = (
        f"ESCALATION REQUIRED: {state.halt_reason or 'Low confidence'}. "
        f"Confidence: {state.confidence_level} ({state.confidence_score:.2f}). "
        f"Conflict: {state.conflict_data}"
    )
    return state


# --- Routing logic ---

def should_escalate(state: RAGState) -> Literal["synthesize", "escalate"]:
    """Conditional edge: route based on confidence and halt status."""
    if state.halted:
        return "escalate"
    if state.confidence_level == "LOW":
        return "escalate"
    return "synthesize"


# --- Build graph (pseudo-code, mirrors LangGraph API) ---

def build_graph():
    """
    In production, this uses langgraph.graph.StateGraph:

        from langgraph.graph import StateGraph, END

        graph = StateGraph(RAGState)
        graph.add_node("route", route_query)
        graph.add_node("search", search_with_confidence)
        graph.add_node("check", check_contradictions)
        graph.add_node("synthesize", synthesize_response)
        graph.add_node("escalate", escalate_to_human)

        graph.set_entry_point("route")
        graph.add_edge("route", "search")
        graph.add_edge("search", "check")
        graph.add_conditional_edges("check", should_escalate, {
            "synthesize": "synthesize",
            "escalate": "escalate",
        })
        graph.add_edge("synthesize", END)
        graph.add_edge("escalate", END)

        return graph.compile()
    """
    # Simplified sequential execution for demo
    async def run(query: str) -> RAGState:
        state = RAGState(query=query)
        state = await route_query(state)
        state = await search_with_confidence(state)
        state = await check_contradictions(state)

        direction = should_escalate(state)
        if direction == "escalate":
            state = await escalate_to_human(state)
        else:
            state = await synthesize_response(state)
        return state

    return run


async def main():
    pipeline = build_graph()

    print("=" * 60)
    print("  corrigible-mcp-tools — LangGraph Pipeline Example")
    print("=" * 60)

    # Normal query — should synthesize
    print("\n--- Query: 'MCP tool patterns' ---")
    result = await pipeline("MCP tool patterns")
    print(f"Stage: {result.stage}")
    print(f"Confidence: {result.confidence_level} ({result.confidence_score:.2f})")
    print(f"Halted: {result.halted}")
    print(f"Response: {result.response}")


if __name__ == "__main__":
    asyncio.run(main())
