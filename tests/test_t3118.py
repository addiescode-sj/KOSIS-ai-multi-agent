"""T3-118: the sub-questions of a decomposed turn run at once (search, then phase 1), and nothing else changes.

- T3-126: sub-questions run as LangGraph Send workers; call_prefix puts a worker's calls between the calls around it.
- The decomposed turn gives the same answer, sub_results, attempts and next-turn table as one-at-a-time (sub_workers=1).
- Graded call order follows the call-order key, so sub-question 1's summarize_stat stays first even when it starts last.
"""

import json
import threading
import time
from types import SimpleNamespace

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from evals.runners.agent import ordered_calls, turn_record
from kosis_agent.graph.main_graph import build_graph
from kosis_agent.observability.tracing import TOOL_PREFIX, agent_turn
from kosis_agent.runtime import _PREFIX, CALL_ORDER, call_order, call_prefix
from kosis_rag.parse.node import parse_query

from tests.test_multiquery import KeyedSearch
from tests.test_workflow import STAT_LLM, Stat, answered

QUESTION = "2024년 경기도 출생아 수와 외국인주민 수 알려줘"  # rules split it in two: 출생 → 101_DT_BIRTH, 외국인 → 110_TX_FOREIGN
WORDS = {"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"}
FIRST, SECOND = "101_DT_BIRTH", "110_TX_FOREIGN"


def in_fan_out() -> bool:
    return bool(_PREFIX.get())  # inside a sub-question worker (call_prefix set)


class SlowSearch(KeyedSearch):
    """KeyedSearch that waits per word: sub-question 1 (출생) is the slow one."""

    def __init__(self, delays: dict[str, float]):
        super().__init__(WORDS)
        self.delays = delays

    def stream(self, inp):
        time.sleep(next((d for w, d in self.delays.items() if w in inp.question), 0.0))
        yield from super().stream(inp)


class SlowStat(Stat):
    """Stat that waits per table key and records the keys that finished."""

    def __init__(self, by_key: dict, delays: dict[str, float]):
        super().__init__(by_key)
        self.delays, self.finished = delays, []

    def __call__(self, question, table_id, **kw):
        time.sleep(self.delays.get(table_id, 0.0))
        out = super().__call__(question, table_id, **kw)
        self.finished.append(table_id)
        return out


def graph(stat, workers, search=None, parse=parse_query):
    return build_graph(search or SlowSearch({"출생": 0.4, "외국인": 0.2}), STAT_LLM, summarize=stat, sub_workers=workers,
                       parse=parse)


def stat_both(delays=None):
    return SlowStat({FIRST: answered(FIRST), SECOND: answered(SECOND)}, delays or {FIRST: 0.4, SECOND: 0.2})


# ---------------------------------------------------------------- call order


def test_call_prefix_puts_worker_calls_between_the_calls_around_them():
    before = call_order()
    batch = call_order()
    with call_prefix([*batch, 1]):
        second = call_order()
    with call_prefix([*batch, 0]):
        first = call_order()
    after = call_order()
    assert before < first < second < after  # worker 0 < worker 1 whatever ran first
    assert first[:2] == [batch[0], 0] and second[:2] == [batch[0], 1]
    assert len(after) == 1  # the prefix does not leak past the block


def test_sub_questions_run_at_once():
    started = time.perf_counter()
    graph(stat_both(), 4).invoke({"messages": [("user", QUESTION)]})
    fast = time.perf_counter() - started
    started = time.perf_counter()
    graph(stat_both(), 1).invoke({"messages": [("user", QUESTION)]})
    assert fast < time.perf_counter() - started  # max_concurrency 1 = one at a time


# ---------------------------------------------------------------- multi node


def test_parallel_turn_matches_one_at_a_time_and_is_faster():
    timed = {}
    states = {}
    for workers in (1, 4):
        started = time.perf_counter()
        states[workers] = graph(stat_both(), workers).invoke({"messages": [("user", QUESTION)]})
        timed[workers] = time.perf_counter() - started
    one, many = states[1], states[4]
    assert many["route"] == "decompose" and len(many["sub_results"]) == 2
    for field in ("sub_results", "attempts", "table_key", "outcome", "active_table", "active_question", "active_multi"):
        assert many[field] == one[field], field
    assert many["messages"][-1].content == one["messages"][-1].content
    assert [r["table_key"] for r in many["sub_results"]] == [FIRST, SECOND]
    assert many["active_table"] == SECOND  # the last answered sub-question, as before
    # one at a time: search 0.4 + 0.2, phase 1 0.4 + 0.2 = 1.2 s; at once: 0.4 + 0.4 = 0.8 s
    assert timed[1] >= 1.2 and timed[4] < 1.05, timed


def test_a_refused_sub_question_keeps_its_place():
    search = SlowSearch({"출생": 0.3})
    search.by_word = {"외국인": SECOND}  # 출생 finds no table: refused, and it is the slow one
    state = graph(stat_both(), 4, search=search).invoke({"messages": [("user", QUESTION)]})
    assert [r["outcome"] for r in state["sub_results"]] == ["refused", "answered"]
    assert state["sub_results"][0]["table_key"] is None and state["active_table"] == SECOND


def test_an_error_in_every_sub_question_fails_the_turn_after_all_finish():
    # T3-119: one failing sub-question no longer fails the turn (tests/test_t3119.py); all failing still does
    stat = SlowStat({FIRST: RuntimeError("phase 1 down"), SECOND: RuntimeError("phase 1 down")}, {FIRST: 0.3})
    with pytest.raises(RuntimeError, match="phase 1 down"):
        graph(stat, 4).invoke({"messages": [("user", QUESTION)]})


def test_progress_events_from_both_sub_questions_reach_the_stream():
    chunks = list(graph(stat_both(), 4).stream({"messages": [("user", QUESTION)]}, stream_mode="custom"))
    readings = [c for c in chunks if isinstance(c, tuple) and c[0] == "reading"]
    assert len(readings) == 2


# ---------------------------------------------------------------- graded call order


def test_graded_calls_keep_sub_question_order_when_the_first_starts_last():
    def late_first(question):  # in a fan-out task, sub-question 1 reaches summarize_stat after sub-question 2
        if in_fan_out() and "출생" in question:
            time.sleep(0.2)
        return parse_query(question)

    provider, memory = TracerProvider(), InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(memory))
    with agent_turn(provider.get_tracer("t3118"), "c1", 0) as (_, spans):
        graph(stat_both({}), 4, parse=late_first).invoke({"messages": [("user", QUESTION)]}, {"callbacks": [spans]})
    finished = memory.get_finished_spans()
    tools = [s for s in finished if s.name.startswith(TOOL_PREFIX)]
    assert tools and all(s.attributes.get(CALL_ORDER) for s in tools)  # every tool span carries its key
    by_start = [s.attributes["gen_ai.tool.call.arguments"] for s in sorted(tools, key=lambda s: s.start_time)
                if s.name == TOOL_PREFIX + "summarize_stat"]
    assert [json.loads(a)["table_key"] for a in by_start] == [SECOND, FIRST]  # the test did reverse the start order
    workers = {s.context.span_id: s.name for s in finished if s.name in ("sub_search", "sub_answer")}
    in_tasks = [s for s in tools if s.name in (TOOL_PREFIX + "search_tables", TOOL_PREFIX + "summarize_stat",
                                               TOOL_PREFIX + "review_answer")]
    assert len(in_tasks) == 6 and all(s.parent.span_id in workers for s in in_tasks)  # under the Send worker spans
    assert sorted(workers.values()) == ["sub_answer", "sub_answer", "sub_search", "sub_search"]
    record = turn_record(finished, "", None)
    graded = [c["args"]["table_key"] for c in record["calls"] if c["name"] == "summarize_stat"]
    assert graded == [FIRST, SECOND]  # the golden k-th summarize_stat still pairs with sub-question k
    names = [c["name"] for c in record["calls"]]
    assert names.index("search_tables") < names.index("summarize_stat")  # all searches before any answer, as before


def test_records_without_keys_fall_back_to_start_time():
    def span(name, start, order=None):
        attributes = {CALL_ORDER: order} if order is not None else {}
        return SimpleNamespace(name=name, start_time=start, attributes=attributes)

    old = [span("b", 2), span("a", 1)]
    assert [s.name for s in ordered_calls(old)] == ["a", "b"]
    jaeger = [span("first", 9, "[5, 0, 7]"), span("second", 1, "[5, 1, 6]")]  # Jaeger returns arrays as JSON text
    assert [s.name for s in ordered_calls(jaeger)] == ["first", "second"]
    mixed = [span("keyed", 9, [3]), span("bare", 1)]  # one span without a key: start time for all
    assert [s.name for s in ordered_calls(mixed)] == ["bare", "keyed"]


# ---------------------------------------------------------------- setting


def test_sub_workers_setting(monkeypatch):
    from backend.app.config import agent_sub_workers

    monkeypatch.delenv("AGENT_SUB_WORKERS", raising=False)
    assert agent_sub_workers() == 4
    monkeypatch.setenv("AGENT_SUB_WORKERS", "1")
    assert agent_sub_workers() == 1
    for bad in ("0", "two", "-1"):
        monkeypatch.setenv("AGENT_SUB_WORKERS", bad)
        with pytest.raises(ValueError):
            agent_sub_workers()
    with pytest.raises(ValueError):
        build_graph(KeyedSearch(WORDS), STAT_LLM, sub_workers=0)
