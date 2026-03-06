
import pytest
from corrigible_mcp.audit import (
    audited, InMemoryAuditLogger, set_audit_logger, get_audit_logger,
)


@pytest.fixture
def audit_logger():
    logger = InMemoryAuditLogger()
    set_audit_logger(logger)
    return logger


@audited(log_alternatives=True)
async def mock_routed_tool(query: str) -> dict:
    return {
        "result": {"answer": "42"},
        "_alternatives": [
            {"method": "brute_force", "reason_rejected": "too slow"},
            {"method": "cache_lookup", "reason_rejected": "cache miss"},
        ],
        "_chosen_method": "indexed_search",
        "_choice_rationale": "index hit, sub-100ms",
    }


@audited
async def mock_failing_tool() -> dict:
    raise ValueError("Something went wrong")


@pytest.mark.asyncio
async def test_audit_logs_success(audit_logger):
    await mock_routed_tool("test query")
    entries = await audit_logger.query()
    assert len(entries) == 1
    e = entries[0]
    assert e.success is True
    assert e.chosen_method == "indexed_search"
    assert len(e.alternatives) == 2
    assert e.alternatives[0].method == "brute_force"


@pytest.mark.asyncio
async def test_audit_logs_failure(audit_logger):
    with pytest.raises(ValueError):
        await mock_failing_tool()
    entries = await audit_logger.query()
    assert len(entries) == 1
    assert entries[0].success is False
    assert "Something went wrong" in entries[0].error


@pytest.mark.asyncio
async def test_audit_captures_args(audit_logger):
    await mock_routed_tool("specific query text")
    entries = await audit_logger.query()
    assert "specific query text" in str(entries[0].args_summary)

