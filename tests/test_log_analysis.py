"""T3-98: how questions were cut and rewritten, read back for analysis (kosis_store.log_metrics.analysis / turn_steps).

PostgreSQL only (JSONB, percentile_cont). Made-up turns and steps, counted by hand:
- r1 multi: split by rule into 2, each search ran on its sub-question, answered
- r2 split by llm into 2 but both found one table, so the turn ran as one ("new"), answered
- r3 a rewritten search sentence (calc one dropped for "year"), the search failed, refused
- r4 plain question, the rewrite step had no LLM and its search sentence was dropped for "region", answered
- r5 harness turn split in 2 (left out unless internal traffic is asked for)
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine

from kosis_store.db import session_scope
from kosis_store.log_metrics import ANALYSIS, MetricFilter, analysis, turn_steps
from kosis_store.log_models import LogBase, RequestLog, RequestRewrite, RequestSpan

PG_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
D20 = date(2026, 11, 20)
R = {n: f"{n:02d}" * 16 for n in range(1, 6)}
CLASSIFY, QUERIES, SEARCH = ("execute_tool classify_question", "execute_tool rewrite_queries",
                             "execute_tool search_tables")


def _turn(n, outcome, kind, *, internal=False):
    reason = {"reason_code": "out_of_scope"} if outcome == "refused" else {}
    return RequestLog(**reason, request_id=R[n], conversation_id=f"c{n}", turn_index=0, is_member=False, is_internal=internal,
                      outcome=outcome, rewrite_kind=kind, question=None if internal else f"질문 {n}", question_len=4,
                      created_at=datetime(2026, 11, 20, n, 0, tzinfo=timezone.utc), latency_ms=1000)


def _span(n, seq, name, *, detail=None, text=None, status="ok", ms=100, kind="tool"):
    return RequestSpan(request_id=R[n], seq=seq, parent_seq=0 if seq else None, name=name,
                       kind="turn" if seq == 0 else kind, stage="agent", start_ms=seq * 10, duration_ms=ms,
                       status=status, detail=detail, text=text, text_len=len(text) if text else None)


def _rows():
    split = lambda n_sub, by: {"n_sub_questions": n_sub, "split_by": by}  # noqa: E731
    return [
        _turn(1, "answered", "multi"), _turn(2, "answered", "new"), _turn(3, "refused", "new"),
        _turn(4, "answered", "new"), _turn(5, "answered", "multi", internal=True),
        # r1: split by rule, two searches on the sub-questions
        _span(1, 0, "invoke_agent"),
        _span(1, 1, CLASSIFY, detail=split(2, "rule"),
              text="sub_question 1: 2024년 출생아 수\nsub_question 2: 2024년 사망자 수\nsplit: 지표가 둘\n"
                   '@@output@@ {"split_by": "rule", "sub_questions": ["2024년 출생아 수", "2024년 사망자 수"]}'),
        _span(1, 2, SEARCH, detail={"route": "found", "picked": ["101_A"], "input_differs": True},
              text="input_question: 2024년 출생아 수", ms=200),
        _span(1, 3, SEARCH, detail={"route": "found", "picked": ["101_B"], "input_differs": True},
              text="input_question: 2024년 사망자 수", ms=400),
        _span(1, 4, "chat qwen", kind="llm", ms=50),
        # r2: split by llm, one table
        _span(2, 0, "invoke_agent"),
        _span(2, 1, CLASSIFY, detail=split(2, "llm"), text="sub_question 1: a\nsub_question 2: b"),
        _span(2, 2, SEARCH, detail={"route": "found", "picked": ["101_A"], "input_differs": True},
              text="input_question: a", ms=300),
        # r3: rewritten search sentence used, search failed
        _span(3, 0, "invoke_agent"),
        _span(3, 1, CLASSIFY, detail=split(0, None)),
        _span(3, 2, QUERIES, detail={"by": "llm", "search_written": True, "calc_written": False, "n_parts": 0,
                                     "search_dropped": None, "calc_dropped": "year", "parts_dropped": None},
              text="search_query: 2023년 서울 출생아 수\nthought: 작년=2023"),
        _span(3, 3, SEARCH, detail={"route": "refuse", "picked": [], "input_differs": True},
              text="input_question: 2023년 서울 출생아 수", status="error", ms=500),
        # r4: plain, rewrite step without LLM
        _span(4, 0, "invoke_agent"),
        _span(4, 1, CLASSIFY, detail=split(0, None)),
        _span(4, 2, QUERIES, detail={"by": "none", "search_written": False, "calc_written": False, "n_parts": 0,
                                     "search_dropped": "region", "calc_dropped": None, "parts_dropped": None}),
        _span(4, 3, SEARCH, detail={"route": "found", "picked": ["101_C"], "input_differs": False}, ms=100),
        # r5: harness
        _span(5, 0, "invoke_agent"),
        _span(5, 1, CLASSIFY, detail=split(2, "rule")),
        RequestRewrite(request_id=R[1], seq=0, kind="sub_question", text="2024년 출생아 수", text_len=10),
        RequestRewrite(request_id=R[1], seq=1, kind="sub_question", text="2024년 사망자 수", text_len=10),
    ]


@pytest.fixture
def pg():
    if not PG_URL:
        pytest.skip("TEST_DATABASE_URL is not set (PostgreSQL integration test)")
    engine = create_engine(PG_URL)
    LogBase.metadata.drop_all(engine)
    LogBase.metadata.create_all(engine)
    with session_scope(engine) as s:
        s.add_all([r for r in _rows() if isinstance(r, RequestLog)])
        s.flush()
        s.add_all([r for r in _rows() if not isinstance(r, RequestLog)])
    yield engine
    LogBase.metadata.drop_all(engine)
    engine.dispose()


def _num(rows):
    return [{k: (float(v) if type(v).__name__ == "Decimal" else v) for k, v in r.items()} for r in rows]


def test_analysis_counts_match_the_hand_counts(pg):
    with session_scope(pg) as s:
        got = analysis(s, MetricFilter(D20, D20))
    assert set(got) == set(ANALYSIS)
    assert got["read_kinds"] == [
        {"rewrite_kind": "new", "n": 3, "answered": 2, "refused": 1, "clarify": 0, "failed": 0},
        {"rewrite_kind": "multi", "n": 1, "answered": 1, "refused": 0, "clarify": 0, "failed": 0}]
    assert got["sub_question_counts"] == [{"n_sub_questions": 2, "n": 2, "run_per_sub_question": 1,
                                           "merged_same_table": 1, "answered": 2}]
    assert got["split_by"] == [{"split_by": "llm", "n": 1, "answered": 1, "not_answered": 0},
                               {"split_by": "rule", "n": 1, "answered": 1, "not_answered": 0}]
    assert got["query_rewrites"] == [{"turns": 2, "search_written": 1, "calc_written": 0, "search_dropped": 1,
                                      "calc_dropped": 1, "search_flagged": 0, "no_llm": 1}]
    assert got["query_drop_reasons"] == [{"stage": "calc", "reason": "year", "n": 1},
                                         {"stage": "search", "reason": "region", "n": 1}]
    assert _num(got["rewritten_input_outcomes"]) == [
        {"input_differs": False, "n": 1, "answered": 1, "answered_share": 1.0},
        {"input_differs": True, "n": 3, "answered": 2, "answered_share": 0.6667}]
    search = next(r for r in got["step_health"] if r["name"] == SEARCH)
    assert (search["kind"], search["n"], search["errors"], float(search["error_rate"])) == ("tool", 5, 1, 0.2)
    assert search["p50_ms"] == 300 and search["p95_ms"] == pytest.approx(480)
    assert all(r["name"] != "invoke_agent" for r in got["step_health"])  # the turn root is not a step


def test_internal_turns_only_when_asked(pg):
    with session_scope(pg) as s:
        got = analysis(s, MetricFilter(D20, D20, include_internal=True))
    assert got["sub_question_counts"][0]["n"] == 3 and {r["split_by"]: r["n"] for r in got["split_by"]}["rule"] == 2


def test_one_turn_reads_as_a_record_of_how_it_was_cut_and_answered(pg):
    with session_scope(pg) as s:
        multi, rewritten, plain, missing = (turn_steps(s, R[1]), turn_steps(s, R[3]), turn_steps(s, R[4]),
                                            turn_steps(s, "ff" * 16))
    assert missing is None
    assert [st["seq"] for st in multi["steps"]] == [0, 1, 2, 3, 4] and multi["turn"]["question"] == "질문 1"
    assert [r["text"] for r in multi["rewrites"]] == ["2024년 출생아 수", "2024년 사망자 수"]
    summary = multi["summary"]
    assert (summary["rewrite_kind"], summary["split_by"], summary["n_sub_questions"]) == ("multi", "rule", 2)
    assert summary["sub_questions"] == ["2024년 출생아 수", "2024년 사망자 수"]
    assert summary["searches"] == [{"input_question": "2024년 출생아 수", "picked": "101_A", "route": "found"},
                                   {"input_question": "2024년 사망자 수", "picked": "101_B", "route": "found"}]
    assert summary["query_rewrite_used"] is False and summary["failed_steps"] == []

    s3 = rewritten["summary"]
    assert (s3["search_query"], s3["calc_query"], s3["query_dropped"]) == ("2023년 서울 출생아 수", None, {"calc": "year"})
    assert s3["query_rewrite_used"] is True and s3["failed_steps"] == [SEARCH]
    assert plain["summary"]["query_rewrite_used"] is False and plain["summary"]["searches"][0]["input_question"] is None


def test_a_step_reads_back_as_reasoning_and_output(pg):
    with session_scope(pg) as s:
        classify = turn_steps(s, R[1])["steps"][1]
    assert classify["reasoning"].splitlines()[-1] == "split: 지표가 둘" and "@@output@@" not in classify["reasoning"]
    assert classify["output"] == {"split_by": "rule", "sub_questions": ["2024년 출생아 수", "2024년 사망자 수"]}

