"""The combined decorator, and the layers when they are stacked."""
import asyncio
import inspect
from concurrent.futures import ThreadPoolExecutor

import pytest

from corrigible_mcp.core import InMemoryAuditLogger, audited, corrigible, with_confidence


async def call(tool, *args):
    """The tool's result, whether it is async or not."""
    result = tool(*args)
    return await result if inspect.isawaitable(result) else result


def as_kind(kind, body):
    async def later(*args):
        return body(*args)
    return later if kind == "async" else body


def routed(query: str) -> dict:
    return {
        "result": {"answer": query},
        "_alternatives": [{"method": "cache", "reason_rejected": "miss"}],
        "_chosen_method": "index",
        "_choice_rationale": "fast",
    }


def run_in_thread(tool):
    with ThreadPoolExecutor(1) as side:
        return side.submit(tool).result()


def run_outside_a_loop(tool, *args):
    """A sync tool writes its entry before it returns only where no event loop runs."""
    return asyncio.run(call(tool, *args)) if inspect.iscoroutinefunction(tool) else tool(*args)


STACKS = {
    "corrigible": lambda f, **o: corrigible(f, audit_logger=o.pop("logger"), **o),
    "by hand": lambda f, **o: audited(with_confidence(f), **o),
}


@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize("stack", STACKS)
def test_notes_for_the_audit_are_logged_and_not_returned(stack, kind):
    logger = InMemoryAuditLogger()
    tool = STACKS[stack](as_kind(kind, routed), logger=logger, log_alternatives=True)
    result = run_outside_a_loop(tool, "q")
    assert result["result"] == {"answer": "q"}
    assert result["confidence"]["level"]
    assert set(result) <= {"result", "confidence", "_circuit"}
    [entry] = logger.entries
    assert [a.method for a in entry.alternatives] == ["cache"]
    assert (entry.chosen_method, entry.choice_rationale) == ("index", "fast")
    assert entry.confidence_score == result["confidence"]["score"]


def test_alternatives_nobody_wants_logged_are_not_returned_either():
    logger = InMemoryAuditLogger()
    result = run_outside_a_loop(corrigible(routed, audit_logger=logger), "q")
    assert set(result) <= {"result", "confidence", "_circuit"}
    assert logger.entries[0].alternatives == [] and logger.entries[0].chosen_method == "index"


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_a_plain_dict_keeps_its_own_keys(kind):
    tool = with_confidence(as_kind(kind, lambda: {"rows": [1], "_own": 2, "_chosen_method": "m"}))
    result = run_outside_a_loop(tool)
    assert result["result"] == {"rows": [1], "_own": 2} and result["_chosen_method"] == "m"


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_a_tool_that_returns_the_same_dict_again_is_logged_alike(kind):
    cached, logger = {**routed("q"), "_fallback_used": True}, InMemoryAuditLogger()
    tool = corrigible(as_kind(kind, lambda: cached), audit_logger=logger, log_alternatives=True)
    results = [run_outside_a_loop(tool)["confidence"]["score"] for _ in range(2)]
    first, second = [(e.chosen_method, [a.method for a in e.alternatives]) for e in logger.entries]
    assert first == second == ("index", ["cache"]) and results[0] == results[1]
    assert cached == {**routed("q"), "_fallback_used": True}


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_a_dict_type_that_cannot_be_copied_is_returned_all_the_same(kind):
    class Row(dict):
        def __copy__(self):
            raise TypeError("not callable")

    result = run_outside_a_loop(with_confidence(as_kind(kind, lambda: Row(rows=[1], _chosen_method="m"))))
    assert type(result["result"]) is Row and result["result"] == {"rows": [1]} and result["_chosen_method"] == "m"
