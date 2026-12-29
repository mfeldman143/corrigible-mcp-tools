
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


def _name(state) -> str:
    """Google's client answers with enums, which never equal their names."""
    return getattr(state, "name", state)


def with_model_armor_check(
    armor_client,
    block_on_injection: bool = True,
    *,
    template_name: str,
):
    """
    Decorator: runs Model Armor sanitization BEFORE tool execution.

    All arguments of the call are screened together, as text. The tool does not
    run if a filter matches, or if Model Armor could not run all its filters
    (it then reports no match). With block_on_injection=False neither stops it.
    An error of the Model Armor call itself is raised either way.

    Sits outside the corrigible stack:
      model_armor_check -> checkpoint -> audit -> circuit_breaker -> confidence -> tool

    Usage:
        from google.cloud import modelarmor_v1

        armor = modelarmor_v1.ModelArmorClient(client_options={
            "api_endpoint": "modelarmor.us-central1.rep.googleapis.com",
        })

        @with_model_armor_check(
            armor,
            template_name="projects/my-project/locations/us-central1/templates/my-template",
        )
        @corrigible(consequence=ConsequenceLevel.HIGH)
        async def process_user_input(text: str) -> dict:
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            # Any argument may carry the injection
            input_text = "\n".join(str(value) for value in (*args, *kwargs.values()))
            if not input_text:
                return await func(*args, **kwargs)

            # Screen with Model Armor
            response = armor_client.sanitize_user_prompt(request={
                "name": template_name,
                "user_prompt_data": {"text": input_text},
            })

            # Check for blocked content
            if block_on_injection and hasattr(response, "sanitization_result"):
                result = response.sanitization_result
                reason = None
                if _name(result.filter_match_state) == "MATCH_FOUND":
                    reason = "model_armor_injection_detected"
                elif _name(getattr(result, "invocation_result", None)) in ("PARTIAL", "FAILURE"):
                    reason = "model_armor_screening_incomplete"
                if reason:
                    return {
                        "blocked": True,
                        "reason": reason,
                        "filter_results": str(result.filter_results),
                    }

            # Passed Model Armor — proceed to corrigible tool stack
            return await func(*args, **kwargs)

        return wrapper
    return decorator


# Defense-in-depth composition example for docs:
#
# @with_model_armor_check(armor_client,    <- Content layer (Model Armor)
#                         template_name=TEMPLATE)
# @my_checkpoint(level=HIGH)               <- Human gate
# @audited(log_alternatives=True)          <- Provenance
# @circuit_breaker(HALT_ON_CONTRADICTION)  <- Conflict detection
# @with_confidence                         <- Uncertainty signal
# async def my_tool(...):                  <- Tool execution
#     ...                                  <- IAM enforces at infra level
