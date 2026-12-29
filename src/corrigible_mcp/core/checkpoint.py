
"""
Checkpoints for MCP tools.

Intervention points based on CONSEQUENCE thresholds, not error rates.
High-stakes decisions get human review. Low-stakes flow through.

Pluggable handlers:
    - ConsoleCheckpointHandler  (local dev — input() prompt)
    - WebhookCheckpointHandler  (production — POST to approval endpoint)
    - Any custom handler implementing CheckpointHandler
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import sys
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Callable, Optional


class ConsequenceLevel(IntEnum):
    """
    How much damage could this tool call do if the agent is wrong?

    LOW:    Read-only queries, reformatting, summarization.
    MEDIUM: State changes that are easily reversible.
    HIGH:   Writes to production data, external API calls with side effects,
            actions that are expensive or impossible to undo.
    """
    LOW = 1
    MEDIUM = 2
    HIGH = 3


@dataclass
class CheckpointRequest:
    """Sent to the handler for human review."""
    tool_name: str
    consequence_level: ConsequenceLevel
    args_summary: dict
    description: str          # what the tool is about to do
    timeout_seconds: float
    fallback: str             # "reject" | "approve" | "raise"
    timestamp: str = ""


@dataclass
class CheckpointDecision:
    """Returned by the handler."""
    approved: bool
    reviewer: str = "unknown"
    reason: str = ""
    modified_args: Optional[dict] = None  # reviewer can modify inputs


class CheckpointHandler(ABC):
    """Protocol for checkpoint backends."""

    @abstractmethod
    async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
        ...


class ConsoleCheckpointHandler(CheckpointHandler):
    """For local development — prompts in the terminal."""

    async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
        print("\n" + "=" * 60)
        print(f"  MY CHECKPOINT — {req.consequence_level.name}")
        print(f"  Tool: {req.tool_name}")
        print(f"  Action: {req.description}")
        print(f"  Args: {json.dumps(req.args_summary, indent=2, default=str)}")
        print(f"  Timeout: {req.timeout_seconds}s (fallback: {req.fallback})")
        print("=" * 60)

        try:
            response = await asyncio.wait_for(
                asyncio.get_event_loop().run_in_executor(
                    None, lambda: input("  Approve? [y/n]: ").strip().lower()
                ),
                timeout=req.timeout_seconds,
            )
            approved = response in ("y", "yes")
            return CheckpointDecision(
                approved=approved, reviewer="console_user",
                reason="manual approval" if approved else "manual rejection",
            )
        except (asyncio.TimeoutError, EOFError):
            approved = req.fallback == "approve"
            return CheckpointDecision(
                approved=approved, reviewer="timeout_fallback",
                reason=f"timeout after {req.timeout_seconds}s, fallback={req.fallback}",
            )


class WebhookCheckpointHandler(CheckpointHandler):
    """
    Production handler — POSTs to an approval endpoint and polls for response.

    Compatible with:
        - Slack interactive messages
        - Custom approval UIs
        - PagerDuty / Opsgenie for critical decisions
    """

    def __init__(self, webhook_url: str, poll_url: Optional[str] = None, poll_interval_s: float = 2.0):
        self.webhook_url = webhook_url
        self.poll_url = poll_url
        self.poll_interval_s = poll_interval_s

    async def request_approval(self, req: CheckpointRequest) -> CheckpointDecision:
        import aiohttp

        payload = {
            "tool_name": req.tool_name,
            "consequence_level": req.consequence_level.name,
            "args_summary": req.args_summary,
            "description": req.description,
            "timeout_seconds": req.timeout_seconds,
        }

        async with aiohttp.ClientSession() as session:
            # Send approval request
            async with session.post(self.webhook_url, json=payload) as resp:
                if resp.status != 200:
                    return CheckpointDecision(
                        approved=(req.fallback == "approve"),
                        reviewer="webhook_error",
                        reason=f"Webhook returned {resp.status}",
                    )
                data = await resp.json()
                request_id = data.get("request_id", "")

            # If no poll URL, treat webhook response as the decision
            if not self.poll_url:
                return CheckpointDecision(
                    approved=data.get("approved", req.fallback == "approve"),
                    reviewer=data.get("reviewer", "webhook"),
                    reason=data.get("reason", ""),
                )

            # Poll for decision
            deadline = time.monotonic() + req.timeout_seconds
            while time.monotonic() < deadline:
                await asyncio.sleep(self.poll_interval_s)
                poll_target = f"{self.poll_url}?request_id={request_id}"
                async with session.get(poll_target) as poll_resp:
                    if poll_resp.status == 200:
                        decision = await poll_resp.json()
                        if decision.get("decided"):
                            return CheckpointDecision(
                                approved=decision.get("approved", False),
                                reviewer=decision.get("reviewer", "poll"),
                                reason=decision.get("reason", ""),
                            )

            # Timeout
            return CheckpointDecision(
                approved=(req.fallback == "approve"),
                reviewer="timeout_fallback",
                reason=f"No response within {req.timeout_seconds}s",
            )


# Module-level default handler
_default_handler: CheckpointHandler = ConsoleCheckpointHandler()


def set_checkpoint_handler(handler: CheckpointHandler):
    global _default_handler
    _default_handler = handler


def get_checkpoint_handler() -> CheckpointHandler:
    return _default_handler


class CheckpointRejectedError(Exception):
    """Raised when a human reviewer rejects the tool call."""
    def __init__(self, tool_name: str, decision: CheckpointDecision):
        self.tool_name = tool_name
        self.decision = decision
        super().__init__(
            f"Checkpoint REJECTED for {tool_name}: {decision.reason} "
            f"(reviewer: {decision.reviewer})"
        )


@contextmanager
def _event_loop():
    """asyncio.run in two halves, so that the tool can run between the review and
    the end of the loop: the end waits for a console prompt nobody answered."""
    loop = asyncio.new_event_loop()
    try:
        yield loop
    finally:
        try:
            left = asyncio.all_tasks(loop)
            for task in left:
                task.cancel()
            if left:
                loop.run_until_complete(asyncio.wait(left))
            loop.run_until_complete(loop.shutdown_asyncgens())
            limit = (300,) if sys.version_info >= (3, 12) else ()
            loop.run_until_complete(loop.shutdown_default_executor(*limit))
        finally:
            loop.close()


def my_checkpoint(
    fn: Optional[Callable] = None,
    *,
    level: ConsequenceLevel = ConsequenceLevel.HIGH,
    timeout_seconds: float = 300,
    fallback: str = "reject",   # "reject" | "approve" | "raise"
    description: str = "",
    handler: Optional[CheckpointHandler] = None,
):
    """
    Decorator: gates tool execution behind human approval
    when consequence level meets or exceeds the threshold.

    Usage:
        @my_checkpoint(level=ConsequenceLevel.HIGH, fallback="reject")
        async def execute_write(table: str, mutation: dict) -> dict:
            ...

    Behavior by consequence level:
        LOW:    Flows through silently. No checkpoint.
        MEDIUM: Logs a warning. Continues execution.
        HIGH:   Pauses. Sends approval request to handler.
                Blocks until approved, rejected, or timeout.
    """
    def decorator(func: Callable) -> Callable:
        tool_name = func.__qualname__
        desc = description or f"Execute {tool_name}"

        async def _review(args: tuple, kwargs: dict) -> Optional[dict]:
            """Ask for approval. Returns None if the tool may run (kwargs then hold
            the reviewer's changes), else what the caller gets instead."""
            target_handler = handler or _default_handler

            # Build sanitized args summary
            args_summary = {}
            for i, a in enumerate(args):
                s = str(a)
                args_summary[f"arg_{i}"] = s[:200] if len(s) > 200 else s
            for k, v in kwargs.items():
                s = str(v)
                args_summary[k] = s[:200] if len(s) > 200 else s

            req = CheckpointRequest(
                tool_name=tool_name,
                consequence_level=level,
                args_summary=args_summary,
                description=desc,
                timeout_seconds=timeout_seconds,
                fallback=fallback,
            )

            decision = await target_handler.request_approval(req)

            if not decision.approved:
                if fallback == "raise":
                    raise CheckpointRejectedError(tool_name, decision)
                # Return rejection payload instead of raising
                return {
                    "checkpoint_rejected": True,
                    "tool": tool_name,
                    "reviewer": decision.reviewer,
                    "reason": decision.reason,
                }

            if decision.modified_args:
                kwargs.update(decision.modified_args)
            return None

        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            if level <= ConsequenceLevel.LOW:
                return await func(*args, **kwargs)

            if level == ConsequenceLevel.MEDIUM:
                # Log warning but proceed
                import logging
                logging.getLogger("corrigible_mcp.checkpoint").warning(
                    f"MEDIUM consequence tool call: {tool_name} args={kwargs}"
                )
                return await func(*args, **kwargs)

            # HIGH: full checkpoint
            rejection = await _review(args, kwargs)
            if rejection is not None:
                return rejection
            return await func(*args, **kwargs)

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            if level <= ConsequenceLevel.LOW:
                return func(*args, **kwargs)
            if level == ConsequenceLevel.MEDIUM:
                import logging
                logging.getLogger("corrigible_mcp.checkpoint").warning(
                    f"MEDIUM consequence: {tool_name}"
                )
                return func(*args, **kwargs)
            # HIGH consequence in sync context — only the review is async, not the tool
            with _event_loop() as loop:
                rejection = loop.run_until_complete(_review(args, kwargs))
                return func(*args, **kwargs) if rejection is None else rejection

        if inspect.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    if fn is not None:
        return decorator(fn)
    return decorator
