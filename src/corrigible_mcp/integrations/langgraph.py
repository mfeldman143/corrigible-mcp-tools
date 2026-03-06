
"""
LangGraph integration patterns for corrigible-mcp-tools.

Provides utilities for using corrigible tool signals as
LangGraph routing conditions:
  - CircuitOpenError -> conditional edge to review node
  - Confidence level -> conditional edge to refine/escalate
  - Audit entries -> state annotations for observability

See examples/langgraph_pipeline.py for a full pipeline example.

Requires: langgraph>=0.2
    pip install corrigible-mcp-tools[langgraph]
"""

from __future__ import annotations

from typing import Any, Callable

from corrigible_mcp.core.circuit_breaker import CircuitOpenError


def confidence_router(
    high_target: str = "respond",
    moderate_target: str = "respond",
    low_target: str = "escalate",
    unknown_target: str = "escalate",
):
    """
    Returns a LangGraph conditional edge function that routes
    based on the confidence level in state.

    Usage with LangGraph:
        graph.add_conditional_edges(
            "search",
            confidence_router(low_target="refine"),
            {"respond": "respond", "refine": "refine", "escalate": "escalate"},
        )
    """
    level_map = {
        "HIGH": high_target,
        "MODERATE": moderate_target,
        "LOW": low_target,
        "UNKNOWN": unknown_target,
    }

    def router(state) -> str:
        confidence_level = getattr(state, "confidence_level", None)
        if confidence_level is None and hasattr(state, "confidence"):
            conf = state.confidence
            if isinstance(conf, dict):
                confidence_level = conf.get("level", "UNKNOWN")
        return level_map.get(confidence_level or "UNKNOWN", unknown_target)

    return router


def circuit_breaker_node(tool_fn: Callable, halt_field: str = "halted", conflict_field: str = "conflict_data"):
    """
    Wraps a corrigible tool call in a LangGraph node that catches
    CircuitOpenError and sets state fields instead of raising.

    Usage:
        graph.add_node("classify", circuit_breaker_node(classify_proposition))
    """
    async def node(state) -> dict:
        try:
            result = await tool_fn(**{k: v for k, v in state.__dict__.items() if not k.startswith("_")})
            return {halt_field: False, "result": result}
        except CircuitOpenError as e:
            return {
                halt_field: True,
                "halt_reason": e.reason,
                conflict_field: e.conflict_data,
            }

    node.__name__ = getattr(tool_fn, "__name__", "circuit_breaker_node")
    return node
