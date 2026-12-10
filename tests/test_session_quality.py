"""T3-111: multi-turn session quality rules (plans/T3-111.md labeling table). Made-up questions only."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, func, select

from kosis_store.db import session_scope
from kosis_store.log_models import LogBase, TurnQuality
from kosis_store.session_quality import Pair, Signals, Turn, detect, load, pairs, rule_signals, similarity

T0 = datetime(2026, 12, 3, 5, 0, tzinfo=timezone.utc)
LATER = T0 + timedelta(hours=2)


def _t(rid, conv, i, minute, question, outcome="answered", retry_of=None):
    return Turn(rid.ljust(32, "0"), conv, i, T0 + timedelta(minutes=minute), question, outcome, retry_of)


def _by_id(rows):
    return {r.request_id[:2]: r for r in rows}


def test_similarity_ignores_spaces_and_punctuation():
    assert similarity("2023년 서울 출생아 수는?", "2023년서울출생아수는") == 1.0
    assert similarity("반려견은 몇 마리야?", "1920년 서울 인구는?") < 0.3


def test_follow_up_with_a_new_condition_is_not_a_rephrase():
    a = _t("a1", "c", 0, 0, "2023년 서울 출산율 알려줘")
    b = _t("b1", "c", 1, 1, "2023년 부산 출산율 알려줘")
    assert rule_signals(Pair(a, b, True)) == Signals()


def test_re_ask_after_a_refusal_is_a_rephrase():
    a = _t("a1", "c", 0, 0, "2020년과 비교해서 얼마나 증가한거야?", "refused")
    b = _t("b1", "c", 1, 1, "2020년과 비교해서 관광객 수가 얼마나 증가한거야?")
    s = rule_signals(Pair(a, b, True))
    assert s.rephrase and not s.repeat


def test_same_question_in_a_new_conversation_is_a_repeat():
    turns = [_t("a1", "c1", 0, 0, "올해 1월부터 5월까지 결혼 몇 건이나 했어?", "error"),
             _t("b1", "c2", 0, 3, "올해 1월부터 5월까지 결혼 몇 건이나 했어?")]
    rows = _by_id(detect(turns, now=LATER))
    assert rows["b1"].repeat_of == turns[0].request_id
    assert rows["b1"].session_label == "bad"
    assert rows["a1"].abandon_after_refusal is True and rows["a1"].session_label == "bad"


def test_cross_conversation_pairs_stay_within_ten_minutes():
    turns = [_t("a1", "c1", 0, 0, "2024년 대구 고령층 인구는?"), _t("b1", "c2", 0, 30, "2024년 대구 고령층 인구는?")]
    assert pairs(turns) == []


def test_retry_button_is_a_repeat_even_without_text():
    a = _t("a1", "c", 0, 0, None, "error")
    b = _t("b1", "c", 1, 1, None, "answered", retry_of="a1".ljust(32, "0"))
    assert rule_signals(Pair(a, b, True)).repeat


def test_negative_reaction_but_not_a_question_with_a_negative_word():
    a = _t("a1", "c", 0, 0, "서울 인구 알려줘")
    for text in ("아니 그거 말고 경기도", "틀렸잖아 다시 알려줘", "왜 서울만 나와?"):
        assert rule_signals(Pair(a, _t("b1", "c", 1, 1, text), True)).negative, text
    for text in ("아니면 부산은?", "인구가 늘었어 줄었어?", "부산말고 서울은?"):
        assert not rule_signals(Pair(a, _t("b1", "c", 1, 1, text), True)).negative, text


def test_conversation_labels_and_open_conversations():
    turns = [_t("a1", "c1", 0, 0, "2023년 서울 출생아 수는?"), _t("a2", "c1", 1, 1, "같은 해 부산은?"),
             _t("b1", "c2", 0, 20, "2025년 외국인 관광객 수", "refused"),
             _t("b2", "c2", 1, 21, "2025년 외국인 관광객 수 알려줘 입국자 기준으로"),
             _t("d1", "c3", 0, 50, "왜 출생아 수가 줄어?", "refused")]
    rows = _by_id(detect(turns, now=T0 + timedelta(minutes=60)))
    assert rows["a2"].session_label == "ok" and rows["a1"].negative_reaction is None
    assert rows["b2"].rephrase_of == turns[2].request_id and rows["b2"].session_label == "suspect"
    assert rows["d1"].abandon_after_refusal is None  # ended 10 minutes ago: may still go on
    assert rows["d1"].session_label == "ok"


def test_load_replaces_the_same_source_and_keeps_the_other(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'q.db'}")
    LogBase.metadata.create_all(engine)
    turns = [_t("a1", "c1", 0, 0, "반려견은 몇 마리야?", "refused"), _t("a2", "c1", 1, 1, "반려견은 몇 마리야?")]
    rows = detect(turns, now=LATER)
    for run in ("r1", "r2"):
        with session_scope(engine) as s:
            load(s, rows, source="rule", run_id=run)
    with session_scope(engine) as s:
        load(s, rows, source="llm", run_id="l1", model="gpt-4.1-mini")
    with session_scope(engine) as s:
        assert s.scalar(select(func.count()).select_from(TurnQuality)) == 4
        assert set(s.scalars(select(TurnQuality.run_id).where(TurnQuality.source == "rule"))) == {"r2"}
