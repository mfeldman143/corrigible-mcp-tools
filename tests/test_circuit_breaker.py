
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
