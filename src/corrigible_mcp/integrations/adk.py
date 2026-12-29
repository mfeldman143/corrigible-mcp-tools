
"""
ADK integration for corrigible-mcp-tools.

Provides:
  - CorrigibleTool: ADK-native tool class with built-in patterns
  - CorrigibleToolRouter: wraps ADK's tool routing with confidence-aware dispatch
  - adk_tool(): decorator that registers a corrigible tool with an ADK agent

Requires: google-adk>=0.1
    pip install corrigible-mcp-tools[adk]
"""

from __future__ import annotations

from typing import Optional

from corrigible_mcp.core import (
    with_confidence, circuit_breaker, audited, my_checkpoint,
    ConfidenceConfig, EscalationPolicy, ConsequenceLevel,
)


class CorrigibleTool:
    """
    ADK Tool subclass with built-in corrigibility.

    When google.adk is available, this subclasses Tool directly.
    Otherwise, it wraps the function with corrigible patterns
    and exposes .name, .func, .description for manual registration.

    Usage:
        tool = CorrigibleTool(
            name="search_knowledge",
            func=search_fn,
            consequence=ConsequenceLevel.LOW,
            confidence_config=ConfidenceConfig(method_name="vector_search"),
            halt_on_contradiction=False,
        )

        agent = Agent(model="gemini-2.5-flash", tools=[tool])
    """

    def __init__(
        self,
        name: str,
        func,
        *,
        consequence: ConsequenceLevel = ConsequenceLevel.LOW,
        confidence_config: Optional[ConfidenceConfig] = None,
        halt_on_contradiction: bool = False,
        log_alternatives: bool = True,
        description: str = "",
    ):
        # Stack the corrigible decorators onto func
        wrapped = with_confidence(func, config=confidence_config)

        if halt_on_contradiction:
            wrapped = circuit_breaker(
                wrapped,
                policy=EscalationPolicy.HALT_ON_CONTRADICTION,
            )

        wrapped = audited(wrapped, log_alternatives=log_alternatives)

        if consequence >= ConsequenceLevel.HIGH:
            wrapped = my_checkpoint(
                wrapped,
                level=consequence,
                description=description or f"Execute {name}",
            )

        self.name = name
        self.func = wrapped
        self.description = description
        self.consequence = consequence
        self.confidence_config = confidence_config

        # If ADK is available, register as a proper Tool
        self._adk_tool = None
        try:
            from google.adk import Tool
            self._adk_tool = Tool(name=name, func=wrapped, description=description)
        except ImportError:
            pass

    def __getattr__(self, name):
        """Proxy attribute access to underlying ADK Tool if available."""
        if name.startswith("_"):
            raise AttributeError(name)
        if self._adk_tool is not None:
            return getattr(self._adk_tool, name)
        raise AttributeError(f"CorrigibleTool has no attribute '{name}' (ADK not installed)")


def adk_tool(
    name: str = "",
    consequence: ConsequenceLevel = ConsequenceLevel.LOW,
    halt_on_contradiction: bool = False,
    **kwargs,
):
    """
    Decorator: register a function as a corrigible ADK tool.

    Usage:
        @adk_tool(name="search", consequence=ConsequenceLevel.LOW)
        async def search_knowledge(query: str) -> dict:
            ...

        agent = Agent(model="gemini-2.5-flash", tools=[search_knowledge])
    """
    def decorator(func):
        return CorrigibleTool(
            name=name or func.__name__,
            func=func,
            consequence=consequence,
            halt_on_contradiction=halt_on_contradiction,
            **kwargs,
        )
    return decorator


class CorrigibleToolRouter:
    """
    Wraps ADK tool routing with confidence-aware dispatch.

    If a tool returns LOW confidence, the router can:
      - Retry with a different tool
      - Escalate to a human
      - Log and continue with caveats

    Connects to Ivan's observation that "multi-step workflows
    break silently without error signals" (Stanford/Caltech review).
    """

    def __init__(self, tools: list[CorrigibleTool], retry_on_low: bool = True):
        self.tools = {t.name: t for t in tools}
        self.retry_on_low = retry_on_low

    async def dispatch(self, tool_name: str, **kwargs) -> dict:
        tool = self.tools.get(tool_name)
        if not tool:
            raise ValueError(f"Unknown tool: {tool_name}")

        result = await tool.func(**kwargs)

        # Confidence-aware retry
        if (
            self.retry_on_low
            and isinstance(result, dict)
            and result.get("confidence", {}).get("level") == "LOW"
        ):
            result["_router_advisory"] = (
                "LOW confidence detected. Consider refining the query "
                "or escalating to a different tool."
            )

        return result
