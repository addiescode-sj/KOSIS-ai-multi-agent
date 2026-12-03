"""T3-99: what a turn answered reaches request_logs (answer_text masked, answer_detail allowed keys only), harness
turns keep neither, and the 90-day purge takes the text with the question. Made-up results, no golden question."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import IntegrityError

from kosis_store.db import session_scope
from kosis_store.log_metrics import purge_questions
from kosis_store.log_models import LogBase, RequestLog
from kosis_store.log_rows import ANSWER_FACTS_MAX, answer_from_turn, row_from_turn
from tests.test_log_schema import _service_turn

offline = pytest.mark.offline

FACT = {"id": "f1", "value": 14010, "unit": "명", "period": "2024", "dims": {"행정구역": "부산광역시"},
        "source_ref": "DT_X|T1|21|2024", "note": "free note", "raw": None, "derivation": None}
STAT = {"outcome": "answered", "text": "2024년 부산 출생아는 14,010명입니다.", "numbers_verified": True,
        "default_applied": {"period": "latest (2024)"}, "result": {"facts": [FACT]},
        "source": {"org_id": "101", "tbl_id": "DT_X", "survey_nm": "인구동향조사", "tbl_nm": "시도별 출생", "url": "u"}}
CHART = {"kind": "line", "title": "부산 출생아 수", "unit": "명",
         "series": [{"name": "부산", "points": [{"label": "2023", "value": 1, "display": "1", "period": "2023"},
                                               {"label": "2024.01", "value": 2, "display": "2", "period": "202401"}]}]}


def _result(**kw) -> dict:
    return {"question": "작년 부산 출생아 010-1234-5678", "answer_origin": "stat", "outcome": "answered",
            "table_key": "101_DT_X", "answer": "2024년 부산 출생아는 14,010명입니다. 문의 a@b.com",
            "stat_answer": STAT, "chart": CHART, "chart_note": None,
            "review": {"numbers_verified": True, "source": True, "chart": True},
            "trace": [{"thought": "작년 부산 출생아 010-1234-5678"}], "resolved_question": "2024년 부산 출생아", **kw}


@offline
def test_the_answer_is_masked_and_the_detail_keeps_allowed_keys_only():
    got = answer_from_turn(_result(chart_note="요청한 막대 대신 선으로 그렸습니다"))
    assert got["answer_text"] == "2024년 부산 출생아는 14,010명입니다. 문의 [이메일]\n요청한 막대 대신 선으로 그렸습니다"
    d = got["answer_detail"]
    assert d["facts"] == [{"id": "f1", "value": 14010, "unit": "명", "period": "2024", "dims": {"행정구역": "부산광역시"}}]
    assert d["source"] == {"org_id": "101", "tbl_id": "DT_X", "survey_nm": "인구동향조사", "tbl_nm": "시도별 출생"}
    assert d["chart"] == {"kind": "line", "unit": "명", "series": [{"name": "부산", "points": 2, "periods": ["2023", "202401"]}]}
    assert (d["origin"], d["table_key"], d["numbers_verified"], d["defaults"]) == ("stat", "101_DT_X", True, {"period": "latest (2024)"})
    assert d["review"] == {"numbers_verified": True, "source": True, "chart": True}
    blob = json.dumps(d, ensure_ascii=False)
    # no question copy, no free note, no chart title, no raw cell reference
    for leak in ("작년", "010-1234", "free note", "부산 출생아 수", "DT_X|T1"):
        assert leak not in blob


@offline
def test_a_multi_query_turn_keeps_each_sub_answer_without_its_question():
    subs = [{"question": "서울 출생아 하위질문", "table_key": "101_DT_X", "outcome": "answered", "reason": None,
             "text": "서울 답", "answer": STAT},
            {"question": "제주 하위질문", "table_key": None, "outcome": "refused", "reason": "no_table", "text": "거절",
             "answer": None}]
    d = answer_from_turn(_result(answer_origin="multi", sub_results=subs))["answer_detail"]
    assert [(s["table_key"], s["outcome"], s.get("reason"), len(s["facts"])) for s in d["subs"]] == [
        ("101_DT_X", "answered", None, 1), (None, "refused", "no_table", 0)]
    assert "하위질문" not in json.dumps(d, ensure_ascii=False)


@offline
def test_refusals_keep_the_sentence_and_errors_or_harness_turns_keep_nothing():
    refused = answer_from_turn({"answer_origin": "refusal", "outcome": "refused", "answer": "맞는 표를 찾지 못했습니다.",
                                "stat_answer": None, "chart": None})
    assert refused == {"answer_text": "맞는 표를 찾지 못했습니다.", "answer_detail": {"origin": "refusal", "outcome": "refused"}}
    assert answer_from_turn(None) == {"answer_text": None, "answer_detail": None}  # the turn raised before a result
    assert answer_from_turn(_result(), is_internal=True) == {"answer_text": None, "answer_detail": None}


@offline
def test_facts_are_capped_and_a_long_answer_is_cut():
    many = {**STAT, "result": {"facts": [{**FACT, "id": f"f{i}"} for i in range(ANSWER_FACTS_MAX + 5)]}}
    got = answer_from_turn(_result(stat_answer=many, answer="가" * 9000))
    assert len(got["answer_detail"]["facts"]) == ANSWER_FACTS_MAX and len(got["answer_text"]) == 8000


@offline
def test_row_from_turn_carries_the_answer():
    finished, _ = _service_turn("answered")
    row = row_from_turn(finished, _result(), question="작년 부산 출생아")
    assert row["answer_text"].startswith("2024년 부산") and row["answer_detail"]["table_key"] == "101_DT_X"
    internal = row_from_turn(finished, _result(), question="골든", is_internal=True)
    assert (internal["question"], internal["answer_text"], internal["answer_detail"]) == (None, None, None)


def _engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'logs.db'}")
    LogBase.metadata.create_all(engine)
    return engine


@offline
@pytest.mark.parametrize("bad", [{"answer_text": "골든 정답 문장"}, {"answer_detail": {"facts": [{"value": 1}]}}])
def test_the_db_refuses_an_answer_on_harness_rows(tmp_path, bad):
    engine = _engine(tmp_path)
    with pytest.raises(IntegrityError), session_scope(engine) as s:
        s.add(RequestLog(request_id=uuid.uuid4().hex, conversation_id="c", turn_index=0, outcome="answered",
                         is_internal=True, **bad))


@offline
def test_purge_takes_the_answer_text_and_keeps_the_detail(tmp_path):
    engine = _engine(tmp_path)
    old, new = datetime(2026, 8, 1, tzinfo=timezone.utc), datetime(2026, 12, 1, tzinfo=timezone.utc)
    with session_scope(engine) as s:
        for at, q in ((old, "옛 질문"), (new, "새 질문")):
            s.add(RequestLog(request_id=uuid.uuid4().hex, conversation_id="c", turn_index=0, outcome="answered",
                             question=q, answer_text="답", answer_detail={"table_key": "K"}, created_at=at))
        # an old row whose question is already gone still loses its answer text
        s.add(RequestLog(request_id=uuid.uuid4().hex, conversation_id="c", turn_index=1, outcome="answered",
                         question=None, answer_text="답만", created_at=old))
    cutoff = datetime(2026, 9, 1, tzinfo=timezone.utc)
    with session_scope(engine) as s:
        assert purge_questions(s, cutoff) == 2
        assert purge_questions(s, cutoff) == 0
    with session_scope(engine) as s:
        rows = {r.turn_index if r.question is None else r.question: r for r in s.scalars(select(RequestLog))}
        assert rows["새 질문"].answer_text == "답"
        assert all(r.answer_text is None for k, r in rows.items() if k != "새 질문")
        assert rows[0].answer_detail == {"table_key": "K"}  # allowed keys stay
