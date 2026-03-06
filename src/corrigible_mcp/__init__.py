
"""
corrigible-mcp-tools

Corrigibility wrappers for MCP tool layers.
Push safety logic to the tool boundary — not the prompt.

Four patterns:
    @with_confidence    — Uncertainty propagation
    @circuit_breaker    — Halt-and-escalate on conflict
    @audited            — Provenance logging with alternatives
    @my_checkpoint   — Consequence-based human review

Usage:
    from corrigible_mcp import with_confidence, circuit_breaker
    from corrigible_mcp import audited, my_checkpoint
    from corrigible_mcp import corrigible  # all four combined
"""

from corrigible_mcp.confidence import (
    with_confidence,
    ConfidenceSignal,
    ConfidenceLevel,
    ConfidenceConfig,
)
from corrigible_mcp.circuit_breaker import (
    circuit_breaker,
    EscalationPolicy,
    CircuitState,
    CircuitOpenError,
)
from corrigible_mcp.audit import (
    audited,
    AuditEntry,
    AuditLogger,
    BigQueryAuditLogger,
    InMemoryAuditLogger,
    set_audit_logger,
)
from corrigible_mcp.checkpoint import (
    my_checkpoint,
    ConsequenceLevel,
    CheckpointHandler,
    ConsoleCheckpointHandler,
    WebhookCheckpointHandler,
    set_checkpoint_handler,
)
from corrigible_mcp.wrappers import corrigible

__all__ = [
    # Confidence
    "with_confidence", "ConfidenceSignal", "ConfidenceLevel", "ConfidenceConfig",
    # Circuit breaker
    "circuit_breaker", "EscalationPolicy", "CircuitState", "CircuitOpenError",
    # Audit
    "audited", "AuditEntry", "AuditLogger",
    "BigQueryAuditLogger", "InMemoryAuditLogger", "set_audit_logger",
    # Checkpoint
    "my_checkpoint", "ConsequenceLevel", "CheckpointHandler",
    "ConsoleCheckpointHandler", "WebhookCheckpointHandler", "set_checkpoint_handler",
    # Combined
    "corrigible",
]

__version__ = "0.1.0"

