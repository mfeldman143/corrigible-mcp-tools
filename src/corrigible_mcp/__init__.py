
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

# Core patterns
from corrigible_mcp.core import (
    with_confidence,
    ConfidenceSignal,
    ConfidenceLevel,
    ConfidenceConfig,
    compute_confidence,
    circuit_breaker,
    EscalationPolicy,
    CircuitState,
    CircuitOpenError,
    CircuitBreakerConfig,
    CircuitBreakerState,
    audited,
    AuditEntry,
    AuditAlternative,
    AuditLogger,
    InMemoryAuditLogger,
    set_audit_logger,
    get_audit_logger,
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
    corrigible,
)

# Backends — imported eagerly for backward compatibility
# (BigQueryAuditLogger was previously in corrigible_mcp.audit)
from corrigible_mcp.backends.bigquery import BigQueryAuditLogger
from corrigible_mcp.backends.firestore import FirestoreAuditLogger

# Integrations (new in v0.2)
from corrigible_mcp.integrations.adk import CorrigibleTool, adk_tool
from corrigible_mcp.integrations.a2a import (
    A2AConfidenceMetadata, A2AAgentCardExtension,
    wrap_a2a_response, read_a2a_confidence,
)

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
    "BigQueryAuditLogger", "FirestoreAuditLogger",
    # Checkpoint
    "my_checkpoint", "ConsequenceLevel", "CheckpointHandler",
    "CheckpointRequest", "CheckpointDecision", "CheckpointRejectedError",
    "ConsoleCheckpointHandler", "WebhookCheckpointHandler",
    "set_checkpoint_handler", "get_checkpoint_handler",
    # Combined
    "corrigible",
    # Integrations
    "CorrigibleTool", "adk_tool",
    "A2AConfidenceMetadata", "A2AAgentCardExtension",
    "wrap_a2a_response", "read_a2a_confidence",
]

__version__ = "0.2.0"
