"""T3-72: the spans of each turn as request_spans rows (plans/T3-72.md option B). Made-up questions only.

The rows come from the same kept spans as the turn row: the skeleton for every span, the allowed keys of each tool's
arguments and result in `detail`, the masked reasoning in `text` (none for harness traffic, NULL after retention).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy import select

from kosis_agent.graph.step_tools import STEP_TOOL_NAMES
from kosis_agent.observability.tracing import ROOT_SPAN
from kosis_store.db import session_scope
from kosis_store.log_collector import TurnLogCollector, db_writer
from kosis_store.log_metrics import purge_span_texts
from kosis_store.log_models import RequestLog, RequestSpan
from kosis_store.log_rows import TOOL_DETAIL, span_rows
from tests.test_log_collector import _graph, _service, store  # noqa: F401 - the store fixture

PHONE = "010-1234-5678"


def _spans(store_engine) -> list[RequestSpan]:
    with session_scope(store_engine) as s:
        return list(s.scalars(select(RequestSpan).order_by(RequestSpan.request_id, RequestSpan.seq)))


def _manual_turn(tracer, *, rewrite_result: dict, conversation="c1"):
    """A turn root with one rewrite_question tool span under it, like the agent's callback draws them."""
    root = tracer.start_span(ROOT_SPAN, attributes={"gen_ai.operation.name": "invoke_agent",
                                                   "gen_ai.conversation.id": conversation, "kosis.turn.index": 0})
    from opentelemetry import trace

    ctx = trace.set_span_in_context(root)
    tool = tracer.start_span("execute_tool rewrite_question", context=ctx, attributes={
        "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": "rewrite_question",
        "gen_ai.tool.call.arguments": json.dumps({"source": f"질문: 2023년 출생아 수 {PHONE}"}, ensure_ascii=False),
        "gen_ai.tool.call.result": json.dumps(rewrite_result, ensure_ascii=False)})
    chat = tracer.start_span("chat qwen", context=trace.set_span_in_context(tool), attributes={
        "gen_ai.operation.name": "chat", "gen_ai.request.model": "qwen", "gen_ai.usage.input_tokens": 40,
        "gen_ai.usage.output_tokens": 7})
    chat.end()
    tool.end()
    root.end()
    return root


REWRITE = {"question": f"2023년 출생아 수 {PHONE}", "by": "llm", "thought": "연도·지표가 있음", "sufficiency": "sufficient",
           "sufficiency_by": "llm", "sufficiency_thought": "", "missing": ["지표", "엉뚱한 값"]}


def test_every_span_of_a_service_turn_becomes_a_row_with_the_tree_and_tool_decisions(store):  # noqa: F811
    http, provider, collector = _service(store, _graph())
    http.post("/chat/stream", json={"question": "2030년 출생아 수", "thread_id": "t1"})
    collector.force_flush()

    with session_scope(store) as s:
        (turn,) = s.scalars(select(RequestLog)).all()
        request_id = turn.request_id
    rows = _spans(store)
    assert rows and all(r.request_id == request_id for r in rows)
    root = rows[0]
    assert (root.seq, root.kind, root.name, root.parent_seq) == (0, "turn", ROOT_SPAN, None)
    seqs = {r.seq for r in rows}
    assert all(r.parent_seq in seqs for r in rows[1:])  # every span hangs off a stored span
    assert all(r.start_ms is not None and r.start_ms >= 0 for r in rows)
    tools = {r.name.removeprefix("execute_tool "): r for r in rows if r.kind == "tool"}
    assert "search_tables" in tools and "classify_question" in tools
    search = tools["search_tables"].detail
    assert search["route"] == "found" and search["picked"] and isinstance(search["stage2_failed"], bool)
    assert all(isinstance(k, str) and isinstance(score, (float, type(None))) for k, score in search["candidates"])
    steps = tools["classify_question"].detail["steps"]
    assert steps and set(steps[0]) <= {"step", "action", "by"}  # the reasoning sentence is not in detail
    # no question or answer text anywhere in detail
    assert all("출생아" not in json.dumps(r.detail or {}, ensure_ascii=False) for r in rows)
    assert collector.counts["written_request_spans"] == len(rows)


def test_reasoning_text_is_masked_and_only_allowed_slot_names_are_kept(store):  # noqa: F811
    provider = TracerProvider()
    collector = TurnLogCollector(db_writer(store))
    provider.add_span_processor(collector)
    root = _manual_turn(provider.get_tracer("test"), rewrite_result=REWRITE)
    collector.finish(root, None, question="2023년 출생아 수 [전화번호]")
    collector.force_flush()

    tool = next(r for r in _spans(store) if r.kind == "tool")
    assert PHONE not in tool.text and "[전화번호]" in tool.text and "thought: 연도·지표가 있음" in tool.text
    assert tool.text_len == len(tool.text)
    assert tool.detail == {"had_feedback": False, "by": "llm", "sufficiency": "sufficient", "sufficiency_by": "llm",
                           "missing": ["지표"]}
    chat = next(r for r in _spans(store) if r.kind == "llm")
    assert (chat.model, chat.input_tokens, chat.output_tokens, chat.detail, chat.text) == ("qwen", 40, 7, None, None)


def test_harness_traffic_keeps_the_tree_but_no_text(store):  # noqa: F811
    http, provider, collector = _service(store, _graph())
    http.post("/chat", json={"question": "골든 문항이라고 가정", "thread_id": "h1"}, headers={"X-Kosis-Internal": "1"})
    collector.force_flush()
    rows = _spans(store)
    assert rows and all(r.text is None and r.text_len is None for r in rows)
    assert any(r.detail for r in rows)  # the decisions are still there


def test_span_rows_builds_no_text_for_internal_turns():
    provider = TracerProvider()
    kept = []

    class Keep(TurnLogCollector):
        def on_end(self, span):
            kept.append(span)

    provider.add_span_processor(Keep(lambda t, r: None))
    _manual_turn(provider.get_tracer("test"), rewrite_result=REWRITE)
    rows = span_rows(kept, "ab" * 16, is_internal=True)
    assert len(rows) == 3 and all(r["text"] is None for r in rows)
    assert span_rows(kept[:1], "ab" * 16) == []  # no turn root: not a service turn


def test_purge_clears_span_text_and_keeps_the_rest(store):  # noqa: F811
    provider = TracerProvider()
    collector = TurnLogCollector(db_writer(store))
    provider.add_span_processor(collector)
    collector.finish(_manual_turn(provider.get_tracer("test"), rewrite_result=REWRITE), None, question="q")
    collector.force_flush()
    with session_scope(store) as s:
        assert purge_span_texts(s, datetime.now(timezone.utc) - timedelta(days=1)) == 0  # not old yet
        assert purge_span_texts(s, datetime.now(timezone.utc) + timedelta(days=1)) == 1
        assert purge_span_texts(s, datetime.now(timezone.utc) + timedelta(days=1)) == 0  # again: nothing to do
    tool = next(r for r in _spans(store) if r.kind == "tool")
    assert tool.text is None and tool.text_len is not None and tool.detail["by"] == "llm"


def test_a_span_ending_after_its_turn_is_counted_not_kept(store):  # noqa: F811
    from opentelemetry import trace

    provider = TracerProvider()
    collector = TurnLogCollector(db_writer(store))
    provider.add_span_processor(collector)
    tracer = provider.get_tracer("test")
    root = tracer.start_span(ROOT_SPAN, attributes={"gen_ai.conversation.id": "c2", "kosis.turn.index": 0})
    late = tracer.start_span("execute_tool retrieve_candidates", context=trace.set_span_in_context(root))
    root.end()
    collector.finish(root, None, question="q")
    late.end()  # a prefetch search still running when the answer ended
    collector.force_flush()
    assert collector.counts["late_span"] == 1 and collector._spans == {}
    assert [r.kind for r in _spans(store)] == ["turn"]


def test_a_bad_tool_result_keeps_the_skeleton(store):  # noqa: F811
    provider = TracerProvider()
    collector = TurnLogCollector(db_writer(store))
    provider.add_span_processor(collector)
    root = _manual_turn(provider.get_tracer("test"), rewrite_result={"missing": 5})  # not a list
    collector.finish(root, None, question="q")
    collector.force_flush()
    tool = next(r for r in _spans(store) if r.kind == "tool")
    assert tool.detail is None and tool.status == "ok" and tool.duration_ms is not None


def test_detail_readers_follow_the_agent_tool_names():
    """TOOL_DETAIL is keyed by the agent's tool names; a renamed tool would silently lose its detail."""
    from kosis_agent.services.chart import make_chart_tool
    from kosis_agent.services.combine import make_combine_values_tool

    agent = {*STEP_TOOL_NAMES, "search_tables", "summarize_stat", make_chart_tool().name,
             make_combine_values_tool().name}
    # rewrite_queries (T3-72, off by default) has no detail reader yet: its spans keep the skeleton only
    assert set(TOOL_DETAIL) == agent - {"rewrite_queries"}
