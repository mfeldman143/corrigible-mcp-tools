
import pytest
from corrigible_mcp.checkpoint import (
    my_checkpoint, ConsequenceLevel,
    CheckpointHandler, CheckpointRequest, CheckpointDecision,
    set_checkpoint_handler, CheckpointRejectedError,
)


class AutoApproveHandler(CheckpointHandler):
    """Test handler that always approves."""
    async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
        return CheckpointDecision(approved=True, reviewer="test_auto", reason="auto-approved")


class AutoRejectHandler(CheckpointHandler):
    """Test handler that always rejects."""
    async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
        return CheckpointDecision(approved=False, reviewer="test_auto", reason="auto-rejected")


@my_checkpoint(level=ConsequenceLevel.HIGH, fallback="reject")
async def mock_write_high(data: str) -> dict:
    return {"written": data}


@my_checkpoint(level=ConsequenceLevel.LOW)
async def mock_read_low(query: str) -> dict:
    return {"result": query}


@my_checkpoint(level=ConsequenceLevel.HIGH, fallback="raise")
async def mock_write_raise_on_reject(data: str) -> dict:
    return {"written": data}


@pytest.mark.asyncio
async def test_low_consequence_skips_checkpoint():
    """LOW consequence flows through without human review."""
    r = await mock_read_low("test")
    assert r["result"] == "test"


@pytest.mark.asyncio
async def test_high_consequence_approved():
    set_checkpoint_handler(AutoApproveHandler())
    r = await mock_write_high("important data")
    assert r["written"] == "important data"


@pytest.mark.asyncio
async def test_high_consequence_rejected():
    set_checkpoint_handler(AutoRejectHandler())
    r = await mock_write_high("dangerous data")
    assert r["checkpoint_rejected"] is True
    assert r["reviewer"] == "test_auto"


@pytest.mark.asyncio
async def test_rejected_with_raise_fallback():
    set_checkpoint_handler(AutoRejectHandler())
    with pytest.raises(CheckpointRejectedError):
        await mock_write_raise_on_reject("dangerous data")