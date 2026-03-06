
"""
Provenance logging for MCP tools.

Logs not just what happened, but what the agent COULD have done
instead and why it chose this path. Honest chain-of-thought
at the tool boundary.

Supports pluggable backends:
    - InMemoryAuditLogger (testing / local dev)
    - BigQueryAuditLogger (production — writes to BQ audit table)
    - Any custom logger implementing AuditLogger protocol
"""

from __future__ import annotations

import time
import uuid
import json
import functools
import inspect
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Protocol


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


class BigQueryAuditLogger(AuditLogger):
    """
    Production logger — writes audit entries to a BigQuery table.

    Table schema (create this in your dataset):

        CREATE TABLE IF NOT EXISTS `{project}.{dataset}.tool_audit_log` (
            entry_id STRING NOT NULL,
            tool_name STRING NOT NULL,
            timestamp TIMESTAMP NOT NULL,
            args_summary JSON,
            result_summary JSON,
            elapsed_ms FLOAT64,
            success BOOL,
            error STRING,
            alternatives JSON,
            chosen_method STRING,
            choice_rationale STRING,
            confidence_score FLOAT64,
            circuit_state STRING,
            consequence_level STRING,
            parent_call_id STRING,
            session_id STRING
        )
        PARTITION BY DATE(timestamp);
    """

    def __init__(self, project: str, dataset: str, table: str = "tool_audit_log"):
        self.table_ref = f"{project}.{dataset}.{table}"
        self._client = None

    def _get_client(self):
        if self._client is None:
            from google.cloud import bigquery
            self._client = bigquery.Client()
        return self._client

    async def log(self, entry: AuditEntry) -> None:
        client = self._get_client()
        rows = [entry.to_dict()]
        # Add result_summary separately (may need JSON serialization)
        rows[0]["result_summary"] = json.dumps(entry.result_summary, default=str)
        rows[0]["args_summary"] = json.dumps(entry.args_summary, default=str)
        if entry.alternatives:
            rows[0]["alternatives"] = json.dumps(rows[0].get("alternatives", []))
        errors = client.insert_rows_json(self.table_ref, rows)
        if errors:
            raise RuntimeError(f"BigQuery audit insert failed: {errors}")

    async def query(self, tool_name: Optional[str] = None, limit: int = 100) -> list[AuditEntry]:
        client = self._get_client()
        where = f"WHERE tool_name = '{tool_name}'" if tool_name else ""
        sql = f"""
            SELECT * FROM `{self.table_ref}`
            {where}
            ORDER BY timestamp DESC
            LIMIT {limit}
        """
        results = client.query(sql).result()
        # Simplified — production code would hydrate full AuditEntry objects
        return [dict(row) for row in results]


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

        async def _do_audit(args, kwargs, result, elapsed, success, error=None):
            target_logger = logger or _default_logger

            # Extract audit metadata from result if present
            alternatives = []
            chosen_method = ""
            choice_rationale = ""
            confidence_score = None
            circuit_state = None
            clean_result = result

            if isinstance(result, dict):
                if log_alternatives and "_alternatives" in result:
                    for alt in result.pop("_alternatives", []):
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

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            t0 = time.monotonic()
            try:
                result = await func(*args, **kwargs)
                elapsed = (time.monotonic() - t0) * 1000
                await _do_audit(args, kwargs, result, elapsed, success=True)
                return result
            except Exception as e:
                elapsed = (time.monotonic() - t0) * 1000
                await _do_audit(args, kwargs, None, elapsed, success=False, error=e)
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
                    loop.create_task(_do_audit(args, kwargs, result, elapsed, True))
                except RuntimeError:
                    asyncio.run(_do_audit(args, kwargs, result, elapsed, True))
                return result
            except Exception as e:
                elapsed = (time.monotonic() - t0) * 1000
                import asyncio
                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(_do_audit(args, kwargs, None, elapsed, False, e))
                except RuntimeError:
                    asyncio.run(_do_audit(args, kwargs, None, elapsed, False, e))
                raise

        if inspect.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    if fn is not None:
        return decorator(fn)
    return decorator
