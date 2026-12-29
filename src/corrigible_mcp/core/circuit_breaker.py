
"""
Circuit breaker for MCP tools.

State machine: CLOSED → OPEN → HALF_OPEN → CLOSED

    CLOSED:    Tool executes normally. Failures increment counter.
    OPEN:      Tool refuses to execute. Returns escalation payload.
    HALF_OPEN: Tool executes one probe call. Success → CLOSED, Failure → OPEN.

Special mode: HALT_ON_CONTRADICTION
    Instead of counting generic failures, the breaker watches for
    a specific classification (e.g., CONTRADICTION_CANDIDATE) and
    halts immediately — surfacing the conflict to the orchestrator
    rather than silently resolving it.
"""

from __future__ import annotations

import time
import functools
import inspect
from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


class CircuitState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class EscalationPolicy(str, Enum):
    """What triggers the breaker to open."""
    FAILURE_COUNT = "failure_count"         # N failures in a window → open
    HALT_ON_CONTRADICTION = "halt_on_contradiction"  # specific signal → immediate halt
    LATENCY_THRESHOLD = "latency_threshold"  # p99 above limit → open


class CircuitOpenError(Exception):
    """Raised when a tool call is blocked by an open circuit."""
    def __init__(self, tool_name: str, reason: str, conflict_data: Any = None, halted: Any = None):
        self.halted = halted    # the circuit_state that this very call halted, for @audited
        self.tool_name = tool_name
        self.reason = reason
        self.conflict_data = conflict_data
        super().__init__(f"Circuit OPEN for {tool_name}: {reason}")


@dataclass
class CircuitBreakerState:
    """Mutable state for a single circuit breaker instance."""
    state: CircuitState = CircuitState.CLOSED
    failure_count: int = 0
    last_failure_time: float = 0.0
    last_success_time: float = 0.0
    last_conflict: Any = None
    total_calls: int = 0
    total_blocked: int = 0
    total_escalations: int = 0


@dataclass
class CircuitBreakerConfig:
    policy: EscalationPolicy = EscalationPolicy.FAILURE_COUNT
    failure_threshold: int = 5           # failures before opening
    recovery_timeout_s: float = 60.0     # seconds before trying HALF_OPEN
    contradiction_key: str = "classification"  # field to check for contradiction
    contradiction_value: str = "CONTRADICTION_CANDIDATE"
    latency_threshold_ms: float = 10000  # for LATENCY_THRESHOLD policy
    max_retries: int = 1                 # retries before escalating


def circuit_breaker(
    fn: Optional[Callable] = None,
    *,
    policy: EscalationPolicy = EscalationPolicy.FAILURE_COUNT,
    failure_threshold: int = 5,
    recovery_timeout_s: float = 60.0,
    contradiction_key: str = "classification",
    contradiction_value: str = "CONTRADICTION_CANDIDATE",
    threshold: Optional[float] = None,  # alias for latency_threshold_ms / 1000
    max_retries: int = 1,
):
    """
    Decorator: wraps a tool with circuit breaker logic.

    Usage:
        @circuit_breaker(policy=EscalationPolicy.HALT_ON_CONTRADICTION)
        async def classify_proposition(prop: str) -> dict:
            ...

        @circuit_breaker(failure_threshold=3, recovery_timeout_s=30)
        async def call_external_api(payload: dict) -> dict:
            ...

    On halt/open, raises CircuitOpenError with full conflict context.
    The orchestrator (LangGraph, ADK, etc.) catches this and decides
    whether to escalate to a human, retry, or abort.
    """
    config = CircuitBreakerConfig(
        policy=policy,
        failure_threshold=failure_threshold,
        recovery_timeout_s=recovery_timeout_s,
        contradiction_key=contradiction_key,
        contradiction_value=contradiction_value,
        latency_threshold_ms=(threshold * 1000) if threshold else 10000,
        max_retries=max_retries,
    )

    def decorator(func: Callable) -> Callable:
        # Each decorated function gets its own state
        cb_state = CircuitBreakerState()
        tool_name = func.__qualname__

        def _check_can_execute():
            """Gate: should this call proceed?"""
            if cb_state.state == CircuitState.CLOSED:
                return True
            if cb_state.state == CircuitState.OPEN:
                elapsed = time.monotonic() - cb_state.last_failure_time
                if elapsed >= config.recovery_timeout_s:
                    cb_state.state = CircuitState.HALF_OPEN
                    return True
                cb_state.total_blocked += 1
                return False
            # HALF_OPEN: allow one probe
            return True

        def _record_success(result: Any):
            if cb_state.state != CircuitState.OPEN:     # a call that began before it opened does not close it
                cb_state.state = CircuitState.CLOSED
                cb_state.failure_count = 0
            cb_state.last_success_time = time.monotonic()
            cb_state.total_calls += 1

        def _record_failure(error: Any = None):
            cb_state.failure_count += 1
            cb_state.last_failure_time = time.monotonic()
            cb_state.total_calls += 1

            if cb_state.failure_count >= config.failure_threshold:
                cb_state.state = CircuitState.OPEN
                cb_state.total_escalations += 1

        def _halt():
            """Open the circuit at once. It stays open for the recovery timeout."""
            cb_state.state = CircuitState.OPEN
            cb_state.last_failure_time = time.monotonic()
            cb_state.total_escalations += 1

        def _check_contradiction(result: Any) -> bool:
            """For HALT_ON_CONTRADICTION: inspect result for conflict signal."""
            if not isinstance(result, dict):
                return False
            val = result.get(config.contradiction_key)
            if val == config.contradiction_value:
                cb_state.last_conflict = result
                return True
            # Also check nested results
            if "result" in result and isinstance(result["result"], dict):
                return result["result"].get(config.contradiction_key) == config.contradiction_value
            return False

        def _check_latency(elapsed_ms: float) -> bool:
            return elapsed_ms > config.latency_threshold_ms

        def _build_escalation(result: Any = None, reason: str = "") -> dict:
            """Build the payload that goes to the orchestrator."""
            return {
                "escalation": True,
                "tool": tool_name,
                "circuit_state": cb_state.state.value,
                "reason": reason,
                "conflict_data": result,
                "failure_count": cb_state.failure_count,
                "total_calls": cb_state.total_calls,
                "total_escalations": cb_state.total_escalations,
            }

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs) -> dict:
            if not _check_can_execute():
                raise CircuitOpenError(
                    tool_name,
                    f"Circuit OPEN ({cb_state.failure_count} failures). "
                    f"Recovery in {config.recovery_timeout_s}s.",
                    cb_state.last_conflict,
                )

            t0 = time.monotonic()
            try:
                result = await func(*args, **kwargs)
            except Exception as e:
                _record_failure(e)
                if cb_state.state == CircuitState.OPEN:
                    raise CircuitOpenError(tool_name, str(e)) from e
                raise

            elapsed = (time.monotonic() - t0) * 1000

            # --- Policy checks ---
            if config.policy == EscalationPolicy.HALT_ON_CONTRADICTION:
                if _check_contradiction(result):
                    _halt()
                    raise CircuitOpenError(
                        tool_name,
                        f"CONTRADICTION_CANDIDATE detected — halting, not resolving.",
                        result,
                        halted=cb_state,
                    )

            if config.policy == EscalationPolicy.LATENCY_THRESHOLD and _check_latency(elapsed):
                _record_failure()
                if cb_state.state == CircuitState.OPEN:
                    raise CircuitOpenError(
                        tool_name,
                        f"Latency {elapsed:.0f}ms exceeds {config.latency_threshold_ms}ms",
                    )
            else:
                _record_success(result)

            # Annotate result with circuit health
            if isinstance(result, dict):
                result["_circuit"] = {
                    "state": cb_state.state.value,
                    "failure_count": cb_state.failure_count,
                    "elapsed_ms": round(elapsed, 1),
                }
            return result

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs) -> dict:
            if not _check_can_execute():
                raise CircuitOpenError(
                    tool_name,
                    f"Circuit OPEN ({cb_state.failure_count} failures).",
                    cb_state.last_conflict,
                )
            t0 = time.monotonic()
            try:
                result = func(*args, **kwargs)
            except Exception as e:
                _record_failure(e)
                if cb_state.state == CircuitState.OPEN:
                    raise CircuitOpenError(tool_name, str(e)) from e
                raise
            elapsed = (time.monotonic() - t0) * 1000

            if config.policy == EscalationPolicy.HALT_ON_CONTRADICTION:
                if _check_contradiction(result):
                    _halt()
                    raise CircuitOpenError(
                        tool_name,
                        "CONTRADICTION_CANDIDATE detected — halting.",
                        result,
                        halted=cb_state,
                    )
            _record_success(result)
            if isinstance(result, dict):
                result["_circuit"] = {
                    "state": cb_state.state.value,
                    "failure_count": cb_state.failure_count,
                    "elapsed_ms": round(elapsed, 1),
                }
            return result

        # Expose state for testing and monitoring
        wrapper = async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper
        wrapper.circuit_state = cb_state  # type: ignore
        wrapper.circuit_config = config   # type: ignore
        return wrapper

    if fn is not None:
        return decorator(fn)
    return decorator
