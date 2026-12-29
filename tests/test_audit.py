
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


# --- a logger that fails ---

class BrokenLogger(InMemoryAuditLogger):
    async def log(self, entry):
        await super().log(entry)
        raise ConnectionError("audit store down")


@pytest.mark.asyncio
async def test_failing_logger_does_not_change_an_async_call(caplog):
    logger = BrokenLogger()

    @audited(logger=logger)
    async def write() -> str:
        return "written"

    @audited(logger=logger)
    async def fail() -> str:
        raise ValueError("the tool's own error")

    assert await write() == "written"
    assert [e.success for e in logger.entries] == [True]    # and it is not logged again as a failure
    with pytest.raises(ValueError, match="the tool's own error"):
        await fail()
    lost = [r for r in caplog.records if r.name == "corrigible_mcp.audit"]
    assert len(lost) == 2 and "write" in lost[0].getMessage() and "audit store down" in str(lost[0].exc_info[1])


def test_failing_logger_does_not_change_a_sync_call(caplog):
    logger = BrokenLogger()

    @audited(logger=logger)
    def write() -> str:
        return "written"

    @audited(logger=logger)
    def fail() -> str:
        raise ValueError("the tool's own error")

    assert write() == "written"
    assert [e.success for e in logger.entries] == [True]
    with pytest.raises(ValueError, match="the tool's own error"):
        fail()
    assert [r.levelname for r in caplog.records if r.name == "corrigible_mcp.audit"] == ["ERROR", "ERROR"]
