
"""
Model Armor + corrigible-mcp-tools: layered defense.

Model Armor screens GenAI I/O for prompt injection and content policy.
Corrigible wrappers screen tool responses for confidence, contradictions,
and consequence.

Together they form a four-layer defense:
  Layer 1: IAM (infrastructure)
  Layer 2: Model Armor (content)
  Layer 3: corrigible-mcp-tools (tool intelligence)
  Layer 4: Agent Guidance (system prompts)

This module provides utilities for composing Model Armor checks
with corrigible tool wrappers in ADK agents.

Requires: google-cloud-modelarmor>=0.1
    pip install corrigible-mcp-tools[model-armor]
"""

from __future__ import annotations

import functools
from typing import Callable


def with_model_armor_check(
    armor_client,
    block_on_injection: bool = True,
):
    """
    Decorator: runs Model Armor sanitization BEFORE tool execution.

    Sits outside the corrigible stack:
      model_armor_check -> checkpoint -> circuit_breaker -> audit -> confidence -> tool

    Usage:
        from google.cloud import modelarmor_v1

        armor = modelarmor_v1.ModelArmorClient()

        @with_model_armor_check(armor)
        @corrigible(consequence=ConsequenceLevel.HIGH)
        async def process_user_input(text: str) -> dict:
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # Extract the input text to screen
            input_text = kwargs.get("text") or kwargs.get("query") or (str(args[0]) if args else "")

            # Screen with Model Armor
            response = armor_client.sanitize_user_prompt(
                name="projects/-/locations/-/templates/-",
                user_prompt_data={"text": input_text},
            )

            # Check for blocked content
            if hasattr(response, "sanitization_result"):
                result = response.sanitization_result
                if result.filter_match_state == "MATCH_FOUND":
                    if block_on_injection:
                        return {
                            "blocked": True,
                            "reason": "model_armor_injection_detected",
                            "filter_results": str(result.filter_results),
                        }

            # Passed Model Armor — proceed to corrigible tool stack
            return await func(*args, **kwargs)

        return wrapper
    return decorator


# Defense-in-depth composition example for docs:
#
# @with_model_armor_check(armor_client)    <- Content layer (Model Armor)
# @my_checkpoint(level=HIGH)               <- Human gate
# @circuit_breaker(HALT_ON_CONTRADICTION)  <- Conflict detection
# @audited(log_alternatives=True)          <- Provenance
# @with_confidence                         <- Uncertainty signal
# async def my_tool(...):                  <- Tool execution
#     ...                                  <- IAM enforces at infra level
