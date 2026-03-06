
"""
Core corrigibility patterns — framework-agnostic decorators.

These patterns work with any Python function, async or sync.
Framework-specific adapters live in corrigible_mcp.integrations.
"""

from corrigible_mcp.core.confidence import (
    with_confidence,
    ConfidenceSignal,
    ConfidenceLevel,
    ConfidenceConfig,
    compute_confidence,
)
from corrigible_mcp.core.circuit_breaker import (
    circuit_breaker,
    EscalationPolicy,
    CircuitState,
    CircuitOpenError,
    CircuitBreakerConfig,
    CircuitBreakerState,
)
from corrigible_mcp.core.audit import (
    audited,
    AuditEntry,
    AuditAlternative,
    AuditLogger,
    InMemoryAuditLogger,
    set_audit_logger,
    get_audit_logger,
)
from corrigible_mcp.core.checkpoint import (
    my_checkpoint,
    ConsequenceLevel,
    CheckpointHandler,
    CheckpointRequest,
    CheckpointDecision,
    CheckpointRejectedError,
    ConsoleCheckpointHandler,
    WebhookCheckpointHandler,
    set_checkpoint_handler,
    get_checkpoint_handler,
)
from corrigible_mcp.core.wrappers import corrigible

__all__ = [
    # Confidence
    "with_confidence", "ConfidenceSignal", "ConfidenceLevel",
    "ConfidenceConfig", "compute_confidence",
    # Circuit breaker
    "circuit_breaker", "EscalationPolicy", "CircuitState",
    "CircuitOpenError", "CircuitBreakerConfig", "CircuitBreakerState",
    # Audit
    "audited", "AuditEntry", "AuditAlternative", "AuditLogger",
    "InMemoryAuditLogger", "set_audit_logger", "get_audit_logger",
    # Checkpoint
    "my_checkpoint", "ConsequenceLevel", "CheckpointHandler",
    "CheckpointRequest", "CheckpointDecision", "CheckpointRejectedError",
    "ConsoleCheckpointHandler", "WebhookCheckpointHandler",
    "set_checkpoint_handler", "get_checkpoint_handler",
    # Combined
    "corrigible",
]
