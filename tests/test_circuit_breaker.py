
import asyncio
import inspect
import sys

import pytest
from corrigible_mcp.circuit_breaker import (
    circuit_breaker, EscalationPolicy, CircuitState, CircuitOpenError,
)


@circuit_breaker(
    policy=EscalationPolicy.HALT_ON_CONTRADICTION,
    contradiction_key="classification",
    contradiction_value="CONTRADICTION_CANDIDATE",
)
async def mock_classify_contradiction(text: str) -> dict:
    return {"classification": "CONTRADICTION_CANDIDATE", "text": text}


@circuit_breaker(
    policy=EscalationPolicy.HALT_ON_CONTRADICTION,
    contradiction_key="classification",
    contradiction_value="CONTRADICTION_CANDIDATE",
)
async def mock_classify_safe(text: str) -> dict:
    return {"classification": "NEW", "text": text}


@circuit_breaker(failure_threshold=2, recovery_timeout_s=0.1)
async def mock_flaky_tool(fail: bool = False) -> dict:
    if fail:
        raise RuntimeError("Simulated failure")
    return {"status": "ok"}


@pytest.mark.asyncio
async def test_halt_on_contradiction():
    with pytest.raises(CircuitOpenError) as exc_info:
        await mock_classify_contradiction("test")
    assert "CONTRADICTION_CANDIDATE" in str(exc_info.value)
    assert exc_info.value.conflict_data is not None


@pytest.mark.asyncio
async def test_safe_classification_passes():
    r = await mock_classify_safe("test")
    assert r["classification"] == "NEW"
    assert "_circuit" in r
    assert r["_circuit"]["state"] == "CLOSED"


@pytest.mark.asyncio
async def test_failure_count_opens_circuit():
    # First failure
    with pytest.raises(RuntimeError):
        await mock_flaky_tool(fail=True)

    # Second failure → opens circuit (wrapped in CircuitOpenError)
    with pytest.raises(CircuitOpenError):
        await mock_flaky_tool(fail=True)

    # Third call → blocked by open circuit
    with pytest.raises(CircuitOpenError):
        await mock_flaky_tool(fail=False)


@pytest.mark.asyncio
async def test_circuit_recovers_after_timeout():
    import asyncio

    # Open the circuit
    for _ in range(2):
        try:
            await mock_flaky_tool(fail=True)
        except (RuntimeError, CircuitOpenError):
            pass

    # Wait for recovery timeout
    await asyncio.sleep(0.15)

    # Should succeed (HALF_OPEN → CLOSED)
    r = await mock_flaky_tool(fail=False)
    assert r["status"] == "ok"


# --- with a clock of our own ---

class Clock:
    """Stands in for the time module. It starts late, as on a machine that has been up for a day."""

    def __init__(self):
        self.now = 100_000.0

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(sys.modules["corrigible_mcp.core.circuit_breaker"], "time", clock)
    return clock


async def call(tool, *args):
    """The tool's result, whether it is async or not."""
    result = tool(*args)
    return await result if inspect.isawaitable(result) else result


def tool_of(kind, body, **options):
    """`body` as a sync or an async tool behind a circuit breaker."""
    async def later(*args):
        return body(*args)
    return circuit_breaker(later if kind == "async" else body, **options)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["async", "sync"])
async def test_a_contradiction_keeps_the_circuit_open(clock, kind):
    seen = []

    def classify(text: str) -> dict:
        seen.append(text)
        return {"classification": "CONTRADICTION_CANDIDATE" if text != "fine" else "NEW", "text": text}

    tool = tool_of(kind, classify, policy=EscalationPolicy.HALT_ON_CONTRADICTION, recovery_timeout_s=60)
    with pytest.raises(CircuitOpenError):
        await call(tool, "one")
    clock.now += 59
    with pytest.raises(CircuitOpenError) as blocked:
        await call(tool, "two")
    assert seen == ["one"]                                  # the second call did not reach the tool
    assert blocked.value.conflict_data["text"] == "one"
    assert (tool.circuit_state.total_blocked, tool.circuit_state.total_escalations) == (1, 1)
    clock.now += 1
    assert (await call(tool, "fine"))["_circuit"]["state"] == "CLOSED"


@pytest.mark.asyncio
async def test_a_call_that_was_already_running_does_not_close_the_circuit(clock):
    halted = asyncio.Event()

    @circuit_breaker(policy=EscalationPolicy.HALT_ON_CONTRADICTION)
    async def classify(text: str) -> dict:
        if text == "slow":
            await halted.wait()
            return {"classification": "NEW"}
        return {"classification": "CONTRADICTION_CANDIDATE"}

    running = asyncio.create_task(classify("slow"))
    await asyncio.sleep(0)
    with pytest.raises(CircuitOpenError):
        await classify("conflict")
    halted.set()
    assert (await running)["_circuit"]["state"] == "OPEN"
    with pytest.raises(CircuitOpenError):
        await classify("next")
    clock.now += 60                                         # but the first call after the timeout does
    assert (await classify("slow"))["_circuit"]["state"] == "CLOSED"


@pytest.mark.asyncio
async def test_slow_calls_in_a_row_open_the_circuit(clock):
    def work(seconds: float) -> dict:
        clock.now += seconds
        return {"took": seconds}

    tool = tool_of("async", work, policy=EscalationPolicy.LATENCY_THRESHOLD, threshold=1.0, failure_threshold=3)
    first, second = await tool(2), await tool(2)
    assert [r["_circuit"]["failure_count"] for r in (first, second)] == [1, 2]
    assert (await tool(0.5))["_circuit"]["failure_count"] == 0          # a fast call starts the count again
    await tool(2)
    await tool(2)
    with pytest.raises(CircuitOpenError, match="Latency 2000ms"):
        await tool(2)
    assert tool.circuit_state.state == CircuitState.OPEN
    assert tool.circuit_state.total_calls == 6                          # each call counts once


@pytest.mark.asyncio
async def test_a_slow_call_is_no_failure_under_another_policy(clock):
    def work() -> dict:
        clock.now += 3600
        return {}

    tool = tool_of("async", work, failure_threshold=1)
    assert (await tool())["_circuit"] == {"state": "CLOSED", "failure_count": 0, "elapsed_ms": 3_600_000.0}
