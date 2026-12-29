
import pytest
from corrigible_mcp.integrations.adk import (
    CorrigibleTool, adk_tool, CorrigibleToolRouter,
)
from corrigible_mcp.core import ConfidenceConfig, ConsequenceLevel


async def raw_search(query: str) -> dict:
    return {
        "result": [{"id": 1, "text": "found"}],
        "_relevance_scores": [0.92],
    }


@pytest.mark.asyncio
async def test_corrigible_tool_wraps_function():
    tool = CorrigibleTool(
        name="search",
        func=raw_search,
        consequence=ConsequenceLevel.LOW,
        confidence_config=ConfidenceConfig(method_name="test_search"),
    )
    assert tool.name == "search"
    result = await tool.func(query="test")
    assert "confidence" in result
    assert result["confidence"]["method"] == "test_search"


@pytest.mark.asyncio
async def test_adk_tool_decorator():
    @adk_tool(name="my_tool", consequence=ConsequenceLevel.LOW)
    async def my_tool(query: str) -> dict:
        return {"result": [{"answer": "42"}]}

    assert my_tool.name == "my_tool"
    result = await my_tool.func(query="test")
    assert "confidence" in result


@pytest.mark.asyncio
async def test_corrigible_tool_router():
    tool = CorrigibleTool(
        name="search",
        func=raw_search,
        consequence=ConsequenceLevel.LOW,
        confidence_config=ConfidenceConfig(method_name="test"),
    )
    router = CorrigibleToolRouter(tools=[tool])
    result = await router.dispatch("search", query="test")
    assert "confidence" in result


@pytest.mark.asyncio
async def test_router_unknown_tool_raises():
    router = CorrigibleToolRouter(tools=[])
    with pytest.raises(ValueError, match="Unknown tool"):
        await router.dispatch("nonexistent", query="test")


@pytest.mark.asyncio
async def test_a_blocked_call_of_an_adk_tool_is_audited(monkeypatch):
    import sys

    from corrigible_mcp import CircuitOpenError, InMemoryAuditLogger

    logger = InMemoryAuditLogger()
    monkeypatch.setattr(sys.modules["corrigible_mcp.core.audit"], "_default_logger", logger)

    async def classify() -> dict:
        return {"classification": "CONTRADICTION_CANDIDATE"}

    tool = CorrigibleTool(name="classify", func=classify, halt_on_contradiction=True)
    for _ in range(2):
        with pytest.raises(CircuitOpenError):
            await tool.func()
    assert [(e.success, e.circuit_state) for e in logger.entries] == [(False, "OPEN"), (False, "OPEN")]
