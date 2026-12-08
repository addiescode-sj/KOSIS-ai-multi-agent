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
    assert set(TOOL_DETAIL) == agent  # T3-98: rewrite_queries has its reader too


# ---------------------------------------------------------------- T3-98: how the question was cut and rewritten
def _tool_turn(tracer, tools: list[tuple[str, dict, dict]], conversation="c9"):
    """A turn root with tool spans [(name, arguments, result)] under it in this order."""
    from opentelemetry import trace

    root = tracer.start_span(ROOT_SPAN, attributes={"gen_ai.operation.name": "invoke_agent",
                                                   "gen_ai.conversation.id": conversation, "kosis.turn.index": 0})
    ctx = trace.set_span_in_context(root)
    for name, args, out in tools:
        tracer.start_span(f"execute_tool {name}", context=ctx, attributes={
            "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name,
            "gen_ai.tool.call.arguments": json.dumps(args, ensure_ascii=False),
            "gen_ai.tool.call.result": json.dumps(out, ensure_ascii=False)}).end()
    root.end()
    return root


def _write(store_engine, tools, question):  # noqa: F811
    provider = TracerProvider()
    collector = TurnLogCollector(db_writer(store_engine))
    provider.add_span_processor(collector)
    collector.finish(_tool_turn(provider.get_tracer("test"), tools), None, question=question)
    collector.force_flush()
    return {r.name.removeprefix("execute_tool "): r for r in _spans(store_engine) if r.kind == "tool"}


QUESTION = "2024년 출생아 수와 사망자 수 알려 줘"
CLASSIFY_SPLIT = {"intent": "search", "sub_questions": ["2024년 출생아 수", f"2024년 사망자 수 {PHONE}"],
                  "combine_op": None, "split_by": "rule",
                  "trace": [{"step": "split", "action": "split", "by": "rule", "thought": "지표가 둘"}]}


def test_sub_questions_come_first_in_the_classify_text_even_when_they_end_on_one_table(store):  # noqa: F811
    tools = _write(store, [("classify_question", {"question": QUESTION}, CLASSIFY_SPLIT)], QUESTION)
    c = tools["classify_question"]
    lines = c.text.splitlines()
    assert lines[:2] == ["sub_question 1: 2024년 출생아 수", "sub_question 2: 2024년 사망자 수 [전화번호]"]
    assert lines[2] == "split: 지표가 둘" and PHONE not in c.text
    assert c.detail["n_sub_questions"] == 2 and c.detail["split_by"] == "rule"


def test_a_step_run_on_another_sentence_keeps_that_input_and_the_same_question_is_not_copied(store):  # noqa: F811
    found = {"route": "found", "picked": [{"key": "101_A"}], "candidates": [{"key": "101_A", "score": 0.9}], "spans": []}
    tools = _write(store, [("search_tables", {"question": "2024년 출생아 수"}, found),
                           ("retrieve_candidates", {"question": QUESTION}, {"candidates": ["101_A"]})], QUESTION)
    search, retrieve = tools["search_tables"], tools["retrieve_candidates"]
    assert search.detail["input_differs"] is True and search.text.splitlines()[0] == "input_question: 2024년 출생아 수"
    assert search.detail["picked"] == ["101_A"]
    assert retrieve.detail["input_differs"] is False and retrieve.text is None  # the turn's own question: no copy


def test_the_rewrite_queries_step_keeps_its_sentences_and_only_closed_drop_codes(store):  # noqa: F811
    out = {"search_query": "2023년 서울 출생아 수", "calc_query": None, "search_dropped": None,
           "calc_dropped": "year", "by": "llm", "thought": f"지표 출생아 수 {PHONE}",
           "search_parts": ["2023년 서울 출생아 수"], "parts_dropped": "free text that is not a code"}
    tools = _write(store, [("rewrite_queries", {"question": "작년 서울 아기 몇 명?"}, out)], "작년 서울 아기 몇 명?")
    q = tools["rewrite_queries"]
    assert q.detail == {"by": "llm", "had_previous": False, "search_written": True, "calc_written": False, "n_parts": 1,
                        "search_dropped": None, "search_flagged": None, "calc_dropped": "year", "parts_dropped": None,
                        "parts_flagged": None}
    assert q.text.splitlines()[:3] == ["search_query: 2023년 서울 출생아 수", "search_part 1: 2023년 서울 출생아 수",
                                       "thought: 지표 출생아 수 [전화번호]"]
    assert json.loads(q.text.splitlines()[3].removeprefix("@@output@@ "))["parts_dropped"] == "free text that is not a code"


def test_the_rewrite_queries_step_records_flagged_sentences_apart_from_dropped(store):  # noqa: F811
    """T3-113: a flagged sentence was used (search_flagged); only form (count for parts) is still dropped."""
    out = {"search_query": "2023년 부산 출생아 수", "search_flagged": "region", "by": "llm", "thought": "",
           "search_parts": None, "parts_flagged": "form"}
    tools = _write(store, [("rewrite_queries", {"question": "작년 붓산 아기 몇 명?"}, out)], "작년 붓산 아기 몇 명?")
    q = tools["rewrite_queries"].detail
    assert (q["search_written"], q["search_flagged"], q["search_dropped"]) == (True, "region", None)
    assert (q["parts_flagged"], q["parts_dropped"]) == (None, "form")


def test_internal_turns_keep_the_new_keys_but_no_text():
    provider = TracerProvider()
    kept = []

    class Keep(TurnLogCollector):
        def on_end(self, span):
            kept.append(span)

    provider.add_span_processor(Keep(lambda t, r: None))
    _tool_turn(provider.get_tracer("test"), [("classify_question", {"question": QUESTION}, CLASSIFY_SPLIT),
                                             ("search_tables", {"question": "2024년 출생아 수"}, {"route": "found"})])
    rows = span_rows(kept, "cd" * 16, is_internal=True, question=None)
    assert all(r["text"] is None for r in rows)
    search = next(r for r in rows if r["name"] == "execute_tool search_tables")
    assert search["detail"]["input_differs"] is None  # no stored question to compare with


# ---------------------------------------------------------------- T3-97: each decision step's output, masked
def test_decision_steps_keep_their_output_without_answer_text_or_values(store):  # noqa: F811
    review = {"text": "2024년 출생아 수는 238,317명입니다.\n\n출처: KOSIS / 인구동향조사", "review": {"source": True},
              "ok": True, "thought": ""}
    search = {"route": "found", "refusal_text": "표를 찾지 못했습니다", "spans": [{"node": "rerank2"}],
              "picked": [{"key": "101_A", "table_name": "출생아수"}],
              "candidates": [{"key": "101_A", "score": 0.4891234567890123}]}  # 16 digits: not a card number
    stat = {"outcome": "answered", "answer": {"text": "238,317명"}, "values": [238317]}
    tools = _write(store, [("classify_question", {"question": QUESTION}, CLASSIFY_SPLIT),
                           ("search_tables", {"question": QUESTION}, search),
                           ("review_answer", {"text": "답"}, review),
                           ("summarize_stat", {"question": QUESTION, "table_key": "101_A"}, stat)], QUESTION)
    out = lambda r: json.loads(r.text.splitlines()[-1].removeprefix("@@output@@ "))  # noqa: E731
    c = out(tools["classify_question"])
    assert c["sub_questions"][1] == "2024년 사망자 수 [전화번호]" and c["split_by"] == "rule"  # masked inside the JSON
    sr = out(tools["search_tables"])
    assert sr["picked"][0]["table_name"] == "출생아수" and "refusal_text" not in sr and "spans" not in sr
    assert sr["candidates"][0]["score"] == 0.489  # rounded, the JSON stays valid
    rv = out(tools["review_answer"])
    assert rv == {"review": {"source": True}, "ok": True, "thought": ""}  # the answer sentence is not kept
    assert all("238,317" not in (r.text or "") for r in tools.values())
    assert "@@output@@" not in (tools["summarize_stat"].text or "")  # no stat output
    assert "question" not in sr and "rewrite_source" not in c  # the typed question is not copied again


def test_internal_turns_keep_no_output():
    provider = TracerProvider()
    kept = []

    class Keep(TurnLogCollector):
        def on_end(self, span):
            kept.append(span)

    provider.add_span_processor(Keep(lambda t, r: None))
    _tool_turn(provider.get_tracer("test"), [("classify_question", {"question": QUESTION}, CLASSIFY_SPLIT)])
    assert all(r["text"] is None for r in span_rows(kept, "ef" * 16, is_internal=True))


def test_a_too_long_output_is_marked_omitted_not_cut(store):  # noqa: F811
    big = {"route": "found", "picked": [{"key": "101_A", "table_name": "가" * 7000}], "candidates": []}
    tools = _write(store, [("search_tables", {"question": QUESTION}, big)], QUESTION)
    last = tools["search_tables"].text.splitlines()[-1]
    assert json.loads(last.removeprefix("@@output@@ ")) == {"omitted": True, "length": json.loads(last.removeprefix("@@output@@ "))["length"]}



# ---------------------------------------------------------------- T3-120 R0: phase 1 check / replan / rewrite steps
def _phase1_steps(attributes: dict[str, dict]) -> list:
    provider = TracerProvider()
    kept = []

    class Keep(TurnLogCollector):
        def on_end(self, span):
            kept.append(span)

    provider.add_span_processor(Keep(lambda t, r: None))
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span(ROOT_SPAN):
        for name, attrs in attributes.items():
            with tracer.start_as_current_span(name, attributes=attrs):
                pass
    return kept


def test_phase1_check_steps_keep_their_t3_120_decisions_and_masked_texts():
    kept = _phase1_steps({
        "plan_check.result": {"check.final": "refused:cell", "replan.why": "skipped:cell",
                              "check.match": "{'missing': ['sum'], 'same_cell': False}"},
        "analyze.llm_rewrite": {"gen_ai.operation.name": "chat", "rewrite.text": "2024년 서울 출생아 수",
                                "rewrite.used": False, "rewrite.route": "lost", "rewrite.lost": "['2024']"},
    })
    rows = {r["name"]: r for r in span_rows(kept, "ef" * 16)}
    assert rows["plan_check.result"]["detail"] == {"check.final": "refused:cell", "replan.why": "skipped:cell"}
    assert "check.match" in rows["plan_check.result"]["text"]
    assert rows["analyze.llm_rewrite"]["detail"] == {"rewrite.route": "lost", "rewrite.used": False}
    assert "rewrite.text: " in rows["analyze.llm_rewrite"]["text"] and "서울 출생아 수" in rows["analyze.llm_rewrite"]["text"]
    internal = {r["name"]: r for r in span_rows(kept, "ef" * 16, is_internal=True)}
    assert internal["plan_check.result"]["detail"] and internal["analyze.llm_rewrite"]["text"] is None


def test_phase1_steps_without_t3_120_attributes_are_rows_as_before():
    """스위치 off: 실전 1 단계 span에 T3-120 속성이 없으면 detail·text가 예전처럼 비어 있다."""
    kept = _phase1_steps({"analyze.plan_check": {"gen_ai.operation.name": "chat", "check.ok": "false",
                                                 "check.kind": "cell", "check.reason": "다른 칸"},
                          "analyze.llm_plan": {"gen_ai.operation.name": "chat"}})
    rows = [r for r in span_rows(kept, "ef" * 16) if r["kind"] != "turn"]
    assert rows and all(r["detail"] is None and r["text"] is None for r in rows)
