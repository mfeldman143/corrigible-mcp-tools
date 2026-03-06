
"""Backward-compatible re-export. Canonical location: corrigible_mcp.core.circuit_breaker"""
from corrigible_mcp.core.circuit_breaker import *  # noqa: F401,F403
from corrigible_mcp.core.circuit_breaker import (
    circuit_breaker, EscalationPolicy, CircuitState, CircuitOpenError,
    CircuitBreakerConfig, CircuitBreakerState,
)
