
"""
Provenance logging for MCP tools.

Logs not just what happened, but what the agent COULD have done
instead and why it chose this path. Honest chain-of-thought
at the tool boundary.

Supports pluggable backends:
    - InMemoryAuditLogger (testing / local dev)
    - BigQueryAuditLogger (production — via corrigible_mcp.backends.bigquery)
    - FirestoreAuditLogger (lightweight — via corrigible_mcp.backends.firestore)
    - Any custom logger implementing AuditLogger protocol
"""

from __future__ import annotations

import time
import uuid
import json
import logging
import functools
import inspect
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Protocol

from corrigible_mcp.core.circuit_breaker import CircuitBreakerState, CircuitOpenError


@dataclass
class AuditAlternative:
    """A path the agent could have taken but didn't."""
    method: str                 # what the alternative was
    reason_rejected: str        # why this path wasn't chosen
    estimated_cost: Optional[float] = None   # estimated $ cost
    estimated_latency_ms: Optional[float] = None


@dataclass
class AuditEntry:
    """Complete provenance record for one tool call."""
    entry_id: str
    tool_name: str
    timestamp: str
    # What happened
    args_summary: dict                       # sanitized input args
    result_summary: Any                      # sanitized output
    elapsed_ms: float
    success: bool
    error: Optional[str] = None
    # What COULD have happened
    alternatives: list[AuditAlternative] = field(default_factory=list)
    # Decision context
    chosen_method: str = ""
    choice_rationale: str = ""
    # Downstream metadata
    confidence_score: Optional[float] = None
    circuit_state: Optional[str] = None
    consequence_level: Optional[str] = None
    # Lineage
    parent_call_id: Optional[str] = None     # for chained tool calls
    session_id: Optional[str] = None

    def to_dict(self) -> dict:
        d = {
            "entry_id": self.entry_id,
            "tool_name": self.tool_name,
            "timestamp": self.timestamp,
            "args_summary": self.args_summary,
            "elapsed_ms": round(self.elapsed_ms, 1),
            "success": self.success,
            "chosen_method": self.chosen_method,
            "choice_rationale": self.choice_rationale,
        }
        if self.error:
            d["error"] = self.error
        if self.alternatives:
            d["alternatives"] = [
                {"method": a.method, "reason_rejected": a.reason_rejected,
                 "estimated_cost": a.estimated_cost,
                 "estimated_latency_ms": a.estimated_latency_ms}
                for a in self.alternatives
            ]
        if self.confidence_score is not None:
            d["confidence_score"] = self.confidence_score
        if self.circuit_state:
            d["circuit_state"] = self.circuit_state
        if self.consequence_level:
            d["consequence_level"] = self.consequence_level
        if self.parent_call_id:
            d["parent_call_id"] = self.parent_call_id
        if self.session_id:
            d["session_id"] = self.session_id
        return d

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), default=str)


class AuditLogger(ABC):
    """Protocol for audit backends."""

    @abstractmethod
    async def log(self, entry: AuditEntry) -> None:
        ...

    @abstractmethod
    async def query(self, tool_name: Optional[str] = None, limit: int = 100) -> list[AuditEntry]:
        ...


class InMemoryAuditLogger(AuditLogger):
    """For testing and local development."""

    def __init__(self):
        self.entries: list[AuditEntry] = []

    async def log(self, entry: AuditEntry) -> None:
        self.entries.append(entry)

    async def query(self, tool_name: Optional[str] = None, limit: int = 100) -> list[AuditEntry]:
        filtered = self.entries
        if tool_name:
            filtered = [e for e in filtered if e.tool_name == tool_name]
        return filtered[-limit:]


# Module-level default logger — override with set_audit_logger()
_default_logger: AuditLogger = InMemoryAuditLogger()


def set_audit_logger(logger: AuditLogger):
    global _default_logger
    _default_logger = logger


def get_audit_logger() -> AuditLogger:
    return _default_logger


def _sanitize_args(args: tuple, kwargs: dict, max_len: int = 500) -> dict:
    """Truncate large args for audit storage."""
    sanitized = {}
    for i, a in enumerate(args):
        s = str(a)
        sanitized[f"arg_{i}"] = s[:max_len] if len(s) > max_len else s
    for k, v in kwargs.items():
        s = str(v)
        sanitized[k] = s[:max_len] if len(s) > max_len else s
    return sanitized


def audited(
    fn: Optional[Callable] = None,
    *,
    log_alternatives: bool = False,
    log_result: bool = True,
    logger: Optional[AuditLogger] = None,
    session_id: Optional[str] = None,
):
    """
    Decorator: logs full provenance for every tool call.

    Put it outside @circuit_breaker: then calls that an open circuit blocks are
    logged as well, and each entry records the state of the circuit.

    Usage:
        @audited(log_alternatives=True)
        async def route_query(query: str, stage: int) -> dict:
            # To log alternatives, include them in the return dict:
            return {
                "result": ...,
                "_alternatives": [
                    {"method": "stage_1_sql", "reason_rejected": "query too complex"},
                    {"method": "stage_3_llm", "reason_rejected": "stage_2 sufficient"},
                ],
                "_chosen_method": "stage_2_hybrid_vector",
                "_choice_rationale": "vector search found 12 candidates above threshold",
            }
    """
    def decorator(func: Callable) -> Callable:
        tool_name = func.__qualname__
        # Set by @circuit_breaker, if that is one of the layers inside this one
        breaker = getattr(func, "circuit_state", None)

        def _state() -> Optional[str]:
            return breaker.state.value if isinstance(breaker, CircuitBreakerState) else None

        def _conflict(error: Exception) -> Any:
            """The result of this call, if it is the one that halted this tool's circuit."""
            own = isinstance(error, CircuitOpenError) and breaker is not None and error.halted is breaker
            return error.conflict_data if own else None

        async def _do_audit(state, args, kwargs, result, elapsed, success, error=None):
            target_logger = logger or _default_logger

            # Extract audit metadata from result if present
            alternatives = []
            chosen_method = ""
            choice_rationale = ""
            confidence_score = None
            circuit_state = None
            clean_result = result

            if isinstance(result, dict):
                considered = result.pop("_alternatives", [])
                if log_alternatives:
                    for alt in considered:
                        alternatives.append(AuditAlternative(
                            method=alt.get("method", ""),
                            reason_rejected=alt.get("reason_rejected", ""),
                            estimated_cost=alt.get("estimated_cost"),
                            estimated_latency_ms=alt.get("estimated_latency_ms"),
                        ))
                chosen_method = result.pop("_chosen_method", "")
                choice_rationale = result.pop("_choice_rationale", "")

                # Pick up signals from other decorators
                if "confidence" in result and isinstance(result["confidence"], dict):
                    confidence_score = result["confidence"].get("score")
                if "_circuit" in result and isinstance(result["_circuit"], dict):
                    circuit_state = result["_circuit"].get("state")
            circuit_state = state or circuit_state

            entry = AuditEntry(
                entry_id=str(uuid.uuid4()),
                tool_name=tool_name,
                timestamp=datetime.now(timezone.utc).isoformat(),
                args_summary=_sanitize_args(args, kwargs),
                result_summary=clean_result if log_result else "<redacted>",
                elapsed_ms=elapsed,
                success=success,
                error=str(error) if error else None,
                alternatives=alternatives,
                chosen_method=chosen_method,
                choice_rationale=choice_rationale,
                confidence_score=confidence_score,
                circuit_state=circuit_state,
                session_id=session_id,
            )

            await target_logger.log(entry)

        async def _write(*args, **kwargs):
            """The tool has run by now. If its entry cannot be written, that is
            reported here and does not change what the caller gets."""
            try:
                await _do_audit(*args, **kwargs)
            except Exception:
                logging.getLogger("corrigible_mcp.audit").exception(
                    "Audit entry for %s was not written", tool_name
                )

        def _audit(*args, **kwargs):
            """Notes the state of the circuit now: the entry may be written later."""
            return _write(_state(), *args, **kwargs)

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            t0 = time.monotonic()
            try:
                result = await func(*args, **kwargs)
                elapsed = (time.monotonic() - t0) * 1000
                await _audit(args, kwargs, result, elapsed, success=True)
                return result
            except Exception as e:
                elapsed = (time.monotonic() - t0) * 1000
                await _audit(args, kwargs, _conflict(e), elapsed, success=False, error=e)
                raise

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            t0 = time.monotonic()
            try:
                result = func(*args, **kwargs)
                elapsed = (time.monotonic() - t0) * 1000
                import asyncio
                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(_audit(args, kwargs, result, elapsed, True))
                except RuntimeError:
                    asyncio.run(_audit(args, kwargs, result, elapsed, True))
                return result
            except Exception as e:
                elapsed = (time.monotonic() - t0) * 1000
                import asyncio
                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(_audit(args, kwargs, _conflict(e), elapsed, False, e))
                except RuntimeError:
                    asyncio.run(_audit(args, kwargs, _conflict(e), elapsed, False, e))
                raise

        if inspect.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    if fn is not None:
        return decorator(fn)
    return decorator
