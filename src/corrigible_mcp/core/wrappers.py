
"""
Combined wrapper: apply all four corrigibility patterns in one decorator.

Usage:
    from corrigible_mcp import corrigible, ConsequenceLevel

    @corrigible(
        consequence=ConsequenceLevel.HIGH,
        halt_on_contradiction=True,
        log_alternatives=True,
    )
    async def ingest_document(doc: str, dataset: str) -> dict:
        ...

Execution order (outermost -> innermost):
    1. my_checkpoint  -- gate before execution
    2. audited           -- log everything, blocked calls too
    3. circuit_breaker   -- halt on conflict
    4. with_confidence   -- annotate result
    5. <your tool fn>    -- the actual work
"""

from __future__ import annotations

import functools
import inspect
from typing import Callable, Optional

from corrigible_mcp.core.confidence import with_confidence, ConfidenceConfig
from corrigible_mcp.core.circuit_breaker import (
    circuit_breaker, EscalationPolicy, CircuitBreakerConfig,
)
from corrigible_mcp.core.audit import audited, AuditLogger
from corrigible_mcp.core.checkpoint import (
    my_checkpoint, ConsequenceLevel, CheckpointHandler,
)


def corrigible(
    fn: Optional[Callable] = None,
    *,
    # Confidence
    confidence_config: Optional[ConfidenceConfig] = None,
    # Circuit breaker
    halt_on_contradiction: bool = False,
    failure_threshold: int = 5,
    recovery_timeout_s: float = 60.0,
    contradiction_key: str = "classification",
    contradiction_value: str = "CONTRADICTION_CANDIDATE",
    # Audit
    log_alternatives: bool = False,
    log_result: bool = True,
    audit_logger: Optional[AuditLogger] = None,
    # Checkpoint
    consequence: ConsequenceLevel = ConsequenceLevel.LOW,
    checkpoint_timeout_s: float = 300,
    checkpoint_fallback: str = "reject",
    checkpoint_handler: Optional[CheckpointHandler] = None,
    description: str = "",
):
    """
    All four corrigibility patterns in one decorator.

    Order of application (outermost first):
        checkpoint -> audit -> circuit_breaker -> confidence -> fn
    """
    def decorator(func: Callable) -> Callable:
        # Layer 4 (innermost): confidence
        wrapped = with_confidence(func, config=confidence_config)

        # Layer 3: circuit breaker
        cb_policy = (
            EscalationPolicy.HALT_ON_CONTRADICTION
            if halt_on_contradiction
            else EscalationPolicy.FAILURE_COUNT
        )
        wrapped = circuit_breaker(
            wrapped,
            policy=cb_policy,
            failure_threshold=failure_threshold,
            recovery_timeout_s=recovery_timeout_s,
            contradiction_key=contradiction_key,
            contradiction_value=contradiction_value,
        )

        # Layer 2: audit, outside the breaker so that it sees blocked calls
        wrapped = audited(
            wrapped,
            log_alternatives=log_alternatives,
            log_result=log_result,
            logger=audit_logger,
        )

        # Layer 1 (outermost): human checkpoint
        wrapped = my_checkpoint(
            wrapped,
            level=consequence,
            timeout_seconds=checkpoint_timeout_s,
            fallback=checkpoint_fallback,
            description=description,
            handler=checkpoint_handler,
        )

        @functools.wraps(func)
        async def async_final(*args, **kwargs):
            return await wrapped(*args, **kwargs)

        @functools.wraps(func)
        def sync_final(*args, **kwargs):
            return wrapped(*args, **kwargs)

        if inspect.iscoroutinefunction(func):
            return async_final
        return sync_final

    if fn is not None:
        return decorator(fn)
    return decorator
