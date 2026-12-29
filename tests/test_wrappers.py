"""The combined decorator, and the layers when they are stacked."""
import asyncio
import functools
import inspect
from concurrent.futures import ThreadPoolExecutor

import pytest

from corrigible_mcp.core import (
    CircuitOpenError, EscalationPolicy, InMemoryAuditLogger, audited, circuit_breaker, corrigible, with_confidence,
)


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


# --- the audit and the circuit breaker ---

@pytest.mark.parametrize("kind", ["async", "sync"])
def test_every_call_is_audited_with_the_state_of_the_circuit(kind):
    ran, logger = [], InMemoryAuditLogger()

    def flaky(fail: bool) -> str:
        ran.append(fail)
        if fail:
            raise RuntimeError("no answer")
        return "ok"

    tool = corrigible(as_kind(kind, flaky), audit_logger=logger, failure_threshold=2)
    run_outside_a_loop(tool, False)
    with pytest.raises(RuntimeError):
        run_outside_a_loop(tool, True)
    for _ in range(2):                                      # the second failure opens it, and the last call is blocked
        with pytest.raises(CircuitOpenError):
            run_outside_a_loop(tool, True)
    assert ran == [False, True, True]
    assert [(e.success, e.circuit_state) for e in logger.entries] == [(True, "CLOSED"), (False, "CLOSED"), (False, "OPEN"), (False, "OPEN")]


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_a_halt_is_audited_with_its_conflict_and_leaks_no_notes(kind):
    logger = InMemoryAuditLogger()

    def classify(text: str) -> dict:
        return {"result": {"classification": "CONTRADICTION_CANDIDATE", "text": text},
                "_chosen_method": "graph", "_alternatives": [{"method": "skip", "reason_rejected": "unsafe"}]}

    tool = corrigible(as_kind(kind, classify), audit_logger=logger, halt_on_contradiction=True, log_alternatives=True)
    with pytest.raises(CircuitOpenError) as halted:
        run_outside_a_loop(tool, "x")
    assert halted.value.conflict_data["result"]["text"] == "x"
    assert not {"_chosen_method", "_alternatives"} & set(halted.value.conflict_data)
    [entry] = logger.entries
    assert (entry.success, entry.circuit_state, entry.chosen_method) == (False, "OPEN", "graph")
    assert [a.method for a in entry.alternatives] == ["skip"] and entry.result_summary["result"]["text"] == "x"


@pytest.mark.asyncio
async def test_calls_in_a_running_loop_are_logged_with_the_state_at_their_end():
    logger = InMemoryAuditLogger()

    def flaky(fail: bool) -> str:
        if fail:
            raise RuntimeError("no answer")
        return "ok"

    tool = corrigible(flaky, audit_logger=logger, failure_threshold=2)
    tool(False)
    for _ in range(2):
        with pytest.raises((RuntimeError, CircuitOpenError)):
            tool(True)
    await asyncio.sleep(0.01)                               # the entries are written now
    assert [e.circuit_state for e in logger.entries] == ["CLOSED", "CLOSED", "OPEN"]

    halting = corrigible(lambda: {"classification": "CONTRADICTION_CANDIDATE"}, audit_logger=logger, halt_on_contradiction=True)
    with pytest.raises(CircuitOpenError):
        halting()
    await asyncio.sleep(0.01)
    assert logger.entries[-1].result_summary["result"] == {"classification": "CONTRADICTION_CANDIDATE"}


@pytest.mark.parametrize("name", ["record", "another"])
@pytest.mark.parametrize("kind", ["async", "sync"])
def test_a_tool_does_not_log_the_conflict_of_another(kind, name):
    logger, others = InMemoryAuditLogger(), InMemoryAuditLogger()

    def record() -> dict:
        return {"classification": "CONTRADICTION_CANDIDATE", "private": "x"}

    inner = corrigible(record, audit_logger=others, halt_on_contradiction=True, log_result=False)
    facade = as_kind(kind, lambda: run_in_thread(inner))
    facade.__qualname__ = inner.__qualname__ if name == "record" else name
    outer = corrigible(facade, audit_logger=logger)
    with pytest.raises(CircuitOpenError):
        run_outside_a_loop(outer)
    assert [e.result_summary for e in others.entries] == ["<redacted>"]
    assert [(e.success, e.result_summary, e.circuit_state) for e in logger.entries] == [(False, None, "CLOSED")]


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_a_blocked_call_is_not_logged_with_the_result_of_another(kind):
    logger = InMemoryAuditLogger()

    def classify(text: str) -> dict:
        return {"classification": "CONTRADICTION_CANDIDATE", "text": text, "confidence": {"score": 0.9}}

    tool = audited(circuit_breaker(as_kind(kind, classify), policy=EscalationPolicy.HALT_ON_CONTRADICTION), logger=logger)
    for text in ("one", "two"):
        with pytest.raises(CircuitOpenError) as stopped:
            run_outside_a_loop(tool, text)
        assert stopped.value.conflict_data["text"] == "one"     # what the caller gets says why it is blocked
    first, second = logger.entries
    assert first.result_summary["text"] == "one" and first.confidence_score == 0.9
    assert (second.args_summary, second.result_summary, second.confidence_score) == ({"arg_0": "two"}, None, None)


def test_a_fallback_tool_keeps_its_conflict_to_itself():
    def halting(name):
        def tool() -> dict:
            return {"classification": "CONTRADICTION_CANDIDATE", "from": name}
        tool.__qualname__ = name
        return circuit_breaker(tool, policy=EscalationPolicy.HALT_ON_CONTRADICTION)

    first, second, logger = halting("first"), halting("second"), InMemoryAuditLogger()

    @functools.wraps(first)
    def either() -> dict:
        try:
            return first()
        except CircuitOpenError:
            return second()

    with pytest.raises(CircuitOpenError):
        audited(either, logger=logger)()
    with pytest.raises(CircuitOpenError):
        audited(lambda: first(), logger=logger)()           # blocked further in, and no circuit of its own
    assert [(e.circuit_state, e.result_summary) for e in logger.entries] == [("OPEN", None), (None, None)]


def test_a_result_that_must_not_be_logged_is_not():
    logger = InMemoryAuditLogger()
    assert run_outside_a_loop(corrigible(routed, audit_logger=logger, log_result=False), "q")["result"] == {"answer": "q"}
    assert logger.entries[0].result_summary == "<redacted>"


def test_without_a_circuit_breaker_no_state_is_recorded():
    logger = InMemoryAuditLogger()
    audited(lambda: "ok", logger=logger)()
    circuit_breaker(audited(lambda: "ok", logger=logger))()    # the audit is inside and cannot know
    assert [e.circuit_state for e in logger.entries] == [None, None]
    audited(lambda: {"_circuit": {"state": "OPEN"}}, logger=logger)()    # as passed on from another tool
    assert logger.entries[-1].circuit_state == "OPEN"
