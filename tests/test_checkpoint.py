
import asyncio
import threading
import time

import pytest
from corrigible_mcp.checkpoint import (
    my_checkpoint, ConsequenceLevel,
    CheckpointHandler, CheckpointRequest, CheckpointDecision,
    set_checkpoint_handler, CheckpointRejectedError, ConsoleCheckpointHandler,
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


# --- sync tools ---

def sync_tool(handler, **options):
    """A HIGH consequence tool that is not async, and the list of what it did."""
    done = []

    @my_checkpoint(level=ConsequenceLevel.HIGH, handler=handler, **options)
    def write(row: str, table: str = "a") -> None:
        done.append((row, table))

    return write, done


def test_approved_sync_tool_runs_once_and_returns():
    write, done = sync_tool(AutoApproveHandler())
    assert write("x") is None
    assert done == [("x", "a")]


def test_approved_sync_tool_gets_the_reviewers_changes():
    class ChangingHandler(CheckpointHandler):
        async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
            return CheckpointDecision(approved=True, reviewer="r", modified_args={"table": "b"})

    write, done = sync_tool(ChangingHandler())
    write("x")
    assert done == [("x", "b")]


def test_rejected_sync_tool_does_not_run():
    write, done = sync_tool(AutoRejectHandler())
    assert write("x")["checkpoint_rejected"] is True
    raising, also_done = sync_tool(AutoRejectHandler(), fallback="raise")
    with pytest.raises(CheckpointRejectedError):
        raising("x")
    assert done == also_done == []


def test_sync_tool_does_not_wait_for_a_late_answer(monkeypatch):
    ran, prompts = threading.Event(), []

    def answer(prompt: str) -> str:
        prompts.append(ran.wait(5))
        time.sleep(0.3)
        prompts.append("answered")
        return "n"

    @my_checkpoint(level=ConsequenceLevel.HIGH, handler=ConsoleCheckpointHandler(), timeout_seconds=0.1, fallback="approve")
    def write() -> str:
        ran.set()
        return "written"

    monkeypatch.setattr("builtins.input", answer)
    assert (write(), write()) == ("written", "written")
    # The tool ran while the prompt was open, and the next one opened only after it:
    # two open prompts would share the lines that are typed.
    assert prompts == [True, "answered", True, "answered"]


@pytest.mark.parametrize("approved", [True, False])
def test_what_the_handler_of_a_sync_tool_leaves_open_is_closed(approved):
    log = []

    class TwoReviewers(CheckpointHandler):
        async def other(self):
            try:
                await asyncio.sleep(2)
                log.append("still asked")
            finally:
                await asyncio.sleep(0.2)
                log.append("asked no more")

        async def answers(self):
            try:
                yield approved
            finally:
                await asyncio.sleep(0.05)
                log.append("unsubscribed")

        async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
            self.task = asyncio.create_task(self.other())
            await asyncio.sleep(0)
            self.feed = self.answers()
            return CheckpointDecision(approved=await self.feed.__anext__(), reviewer="r")

    write, done = sync_tool(TwoReviewers())
    write("x")
    assert sorted(log) == ["asked no more", "unsubscribed"] and len(done) == approved


@pytest.mark.asyncio
async def test_approved_async_tool_gets_the_reviewers_changes():
    class ChangingHandler(CheckpointHandler):
        async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
            return CheckpointDecision(approved=True, reviewer="r", modified_args={"table": "b"})

    @my_checkpoint(level=ConsequenceLevel.HIGH, handler=ChangingHandler())
    async def write(row: str, table: str = "a") -> tuple:
        return row, table

    assert await write("x") == ("x", "b")
