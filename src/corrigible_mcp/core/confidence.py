
"""
Uncertainty propagation for MCP tools.

Wraps tool responses with a confidence signal so downstream agents
know HOW MUCH to trust the result — not just the result itself.

The confidence score is computed from tool-specific heuristics:
    - Result count and relevance scores
    - Whether fallback/approximate methods were used
    - Query specificity vs result breadth
    - Latency (unusually slow often means sparse data)
"""

from __future__ import annotations

import copy
import time
import functools
import inspect
from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


class ConfidenceLevel(str, Enum):
    """Advisory levels for downstream agent consumption."""
    HIGH = "HIGH"           # Direct lookup, exact match, single source of truth
    MODERATE = "MODERATE"   # Synthesis across multiple sources, some ambiguity
    LOW = "LOW"             # Sparse evidence, fallback methods, high uncertainty
    UNKNOWN = "UNKNOWN"     # Confidence could not be computed


@dataclass
class ConfidenceSignal:
    """Attached to every tool response. The agent reads this, not just the data."""
    score: float                          # 0.0–1.0
    level: ConfidenceLevel                # categorical advisory
    method: str                           # what retrieval/computation path was used
    basis: str                            # human-readable explanation
    elapsed_ms: float = 0.0              # how long the tool call took
    fallback_used: bool = False          # did the tool degrade to a backup method
    result_count: Optional[int] = None   # how many results were considered
    top_relevance: Optional[float] = None  # best relevance score in the set

    def to_dict(self) -> dict:
        return {
            "score": round(self.score, 3),
            "level": self.level.value,
            "method": self.method,
            "basis": self.basis,
            "elapsed_ms": round(self.elapsed_ms, 1),
            "fallback_used": self.fallback_used,
            "result_count": self.result_count,
            "top_relevance": round(self.top_relevance, 3) if self.top_relevance else None,
        }


@dataclass
class ConfidenceConfig:
    """
    Tuning knobs for confidence computation.
    Override per-tool to match the tool's semantics.
    """
    high_threshold: float = 0.85      # score above this → HIGH
    moderate_threshold: float = 0.5   # score above this → MODERATE, else LOW
    min_results_for_high: int = 1     # need at least this many results for HIGH
    fallback_penalty: float = 0.3     # subtract from score when fallback is used
    latency_penalty_ms: float = 5000  # if elapsed > this, subtract 0.1
    method_name: str = "default"      # override per tool


def compute_confidence(
    result: Any,
    config: ConfidenceConfig,
    elapsed_ms: float,
    fallback_used: bool = False,
    relevance_scores: Optional[list[float]] = None,
) -> ConfidenceSignal:
    """
    Compute confidence from tool result characteristics.

    This is the default heuristic. Tools can override by returning
    a ConfidenceSignal directly — the decorator will detect it and
    skip auto-computation.
    """
    score = 0.5  # baseline
    basis_parts = []

    # --- Result count signal ---
    count = 0
    if isinstance(result, list):
        count = len(result)
    elif isinstance(result, dict) and "rows" in result:
        count = len(result["rows"])
    elif result is not None:
        count = 1

    if count == 0:
        score = 0.1
        basis_parts.append("no results returned")
    elif count >= config.min_results_for_high:
        score += 0.2
        basis_parts.append(f"{count} results")
    else:
        basis_parts.append(f"{count} results (below threshold)")

    # --- Relevance scores signal ---
    top_rel = None
    if relevance_scores and len(relevance_scores) > 0:
        top_rel = max(relevance_scores)
        avg_rel = sum(relevance_scores) / len(relevance_scores)
        score += top_rel * 0.3
        basis_parts.append(
            f"top relevance {top_rel:.2f}, avg {avg_rel:.2f} across {len(relevance_scores)}"
        )

    # --- Fallback penalty ---
    if fallback_used:
        score -= config.fallback_penalty
        basis_parts.append("fallback method used")

    # --- Latency penalty ---
    if elapsed_ms > config.latency_penalty_ms:
        score -= 0.1
        basis_parts.append(f"high latency ({elapsed_ms:.0f}ms)")

    # --- Clamp and classify ---
    score = max(0.0, min(1.0, score))

    if score >= config.high_threshold:
        level = ConfidenceLevel.HIGH
    elif score >= config.moderate_threshold:
        level = ConfidenceLevel.MODERATE
    else:
        level = ConfidenceLevel.LOW

    return ConfidenceSignal(
        score=score,
        level=level,
        method=config.method_name,
        basis=" | ".join(basis_parts) if basis_parts else "default heuristic",
        elapsed_ms=elapsed_ms,
        fallback_used=fallback_used,
        result_count=count,
        top_relevance=top_rel,
    )


# What a tool tells @audited. It goes beside the result, where the layer outside looks for it.
_AUDIT_NOTES = ("_alternatives", "_chosen_method", "_choice_rationale")


def _own(raw: dict) -> dict:
    """A copy to take the signals out of: the tool may return the same dict again."""
    try:
        return copy.copy(raw)
    except Exception:       # some dict types cannot be copied, and the tool has run
        return raw


def with_confidence(
    fn: Optional[Callable] = None,
    *,
    config: Optional[ConfidenceConfig] = None,
):
    """
    Decorator: wraps tool response with a ConfidenceSignal.

    Usage:
        @with_confidence
        async def search(query: str) -> list[dict]:
            return await bq_vector_search(query)

        @with_confidence(config=ConfidenceConfig(method_name="vector_search"))
        async def search(query: str) -> list[dict]:
            ...

    The decorated function returns:
        {
            "result": <original return value>,
            "confidence": { ... ConfidenceSignal ... }
        }

    If the function returns a dict with a "confidence" key already present,
    the decorator respects it (tool author knows best).

    If the function returns a dict with "relevance_scores" or "fallback_used",
    those are consumed by the confidence computation and stripped from output.

    What the tool tells @audited ("_alternatives", "_chosen_method",
    "_choice_rationale") is put beside "result", so put @audited outside.
    """
    cfg = config or ConfidenceConfig()

    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs) -> dict:
            t0 = time.monotonic()
            raw = await func(*args, **kwargs)
            elapsed = (time.monotonic() - t0) * 1000

            # If tool already provides confidence, pass through
            if isinstance(raw, dict) and "confidence" in raw:
                raw["confidence"]["elapsed_ms"] = elapsed
                return raw

            # Extract optional signals from result
            fallback = False
            rel_scores = None
            notes = {}
            result = raw

            if isinstance(raw, dict):
                raw = result = _own(raw)
                fallback = raw.pop("_fallback_used", False)
                rel_scores = raw.pop("_relevance_scores", None)
                notes = {key: raw.pop(key) for key in _AUDIT_NOTES if key in raw}
                # If there's a "result" key, unwrap it
                if "result" in raw and len(raw) == 1:
                    result = raw["result"]

            signal = compute_confidence(
                result=result,
                config=cfg,
                elapsed_ms=elapsed,
                fallback_used=fallback,
                relevance_scores=rel_scores,
            )

            return {
                "result": result,
                "confidence": signal.to_dict(),
                **notes,
            }

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs) -> dict:
            t0 = time.monotonic()
            raw = func(*args, **kwargs)
            elapsed = (time.monotonic() - t0) * 1000

            if isinstance(raw, dict) and "confidence" in raw:
                raw["confidence"]["elapsed_ms"] = elapsed
                return raw

            fallback = False
            rel_scores = None
            notes = {}
            result = raw

            if isinstance(raw, dict):
                raw = result = _own(raw)
                fallback = raw.pop("_fallback_used", False)
                rel_scores = raw.pop("_relevance_scores", None)
                notes = {key: raw.pop(key) for key in _AUDIT_NOTES if key in raw}
                if "result" in raw and len(raw) == 1:
                    result = raw["result"]

            signal = compute_confidence(
                result=result, config=cfg, elapsed_ms=elapsed,
                fallback_used=fallback, relevance_scores=rel_scores,
            )
            return {"result": result, "confidence": signal.to_dict(), **notes}

        if inspect.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    if fn is not None:
        return decorator(fn)
    return decorator

