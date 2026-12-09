"""T3-131 이어 묻기 해석 문장 검사의 계산 낱말(AGENT_READING_OPS)과 검사 탈락 기록.

12/9 QA "두 지역 합치면 전국 혼인 건수의 몇 %야?": 27B는 이어 묻기로 읽었는데 그 문장이 낱말 검사(verify_reading)에서
떨어져, 질문에 지표가 있으면 원문만으로 새로 찾고(연도·지역 빠짐), 없으면 직전 질문을 그대로 이어 붙였다(_carried_search).
27B는 가짜(정해 둔 TurnStep)이고 검사·대체 경로·trace는 진짜 코드다."""

from __future__ import annotations

import pytest

from kosis_agent.graph.context import LLMReading, reading_fault, verify_reading
from kosis_agent.graph.react import TurnStep, UnderstandStep
from kosis_agent.graph.step_tools import classify
from kosis_rag.parse.node import parse_query as parse

PREV = "2024년 서울과 경기의 혼인 건수를 비교해줘"
Q_PERCENT_SIGN = "그럼 두 지역을 합치면 전국 혼인 건수의 몇 %야?"  # 지표 있음 → 떨어지면 원문 새 검색(①)
Q_NO_MEASURE = "그럼 전국 기준으로 두 지역 합치면 몇 %야?"  # 지표 없음 → 떨어지면 직전 질문을 이어 붙임(②)


def reading(text: str) -> LLMReading:
    return LLMReading(standalone_question=text, use_previous_table=True)


# ---------------------------------------------------------------- 검사 (verify_reading · reading_fault)

@pytest.mark.parametrize("standalone", [
    "2024년 서울과 경기의 혼인 건수가 전국 혼인 건수의 몇 퍼센트야?",
    "2024년 서울과 경기의 혼인 건수 합계는 전국 혼인 건수의 몇 %야?",
    "2024년 서울과 경기의 혼인 건수 합이 전국 대비 몇 %야?",
    "2024년 서울과 경기 혼인 건수 합이 전국 혼인 건수에서 차지하는 비율은?",
    "2024년 서울과 경기 혼인 건수의 전국 대비 비중은?",
])
@pytest.mark.parametrize("question", [Q_PERCENT_SIGN, Q_NO_MEASURE])
def test_calculation_words_pass_only_with_the_switch(standalone, question):
    assert not verify_reading(reading(standalone), PREV, question, parse)  # 지금 동작(스위치 끔): 떨어짐
    assert reading_fault(reading(standalone), PREV, question, parse).startswith("word:")
    assert verify_reading(reading(standalone), PREV, question, parse, ops=True)


@pytest.mark.parametrize("question", ["부산은?", "2023년은?", "그럼 경기만 알려줘", "부산 합계출산율은?",
                                      "취업 프로그램 참여자는?", "종합하면 어때?", "노후 대비 저축은?", "통합하면?"])
def test_no_calculation_cue_in_the_question_keeps_the_check(question):
    """계산 단서가 없는 이어 묻기(합계출산율·프로그램·종합·노후 대비 같은 낱말 포함)에 27B가 비율·합계를 끼워 넣으면
    스위치를 켜도 떨어진다(묻지 않은 계산 금지, Fable 검토 1번)."""
    previous = "2024년 서울 혼인 건수 알려줘"
    for standalone in ("2024년 부산 혼인 건수 비율은?", "2023년 서울 혼인 건수 합계는?", "2024년 경기 혼인 건수 비중은?"):
        assert not verify_reading(reading(standalone), previous, question, parse, ops=True)


def test_cue_kind_opens_only_its_own_words():
    """합 단서는 합·합계만, 비율 단서는 퍼센트·비율·비중·대비·차지만 넘긴다(Fable 검토 2번)."""
    sum_only = "그럼 두 지역 합치면 몇 건이야?"
    assert verify_reading(reading("2024년 서울과 경기의 혼인 건수 합계는 몇 건이야?"), PREV, sum_only, parse, ops=True)
    assert not verify_reading(reading("2024년 서울과 경기의 혼인 건수 비율은 몇 건이야?"), PREV, sum_only, parse, ops=True)
    rate_only = "그럼 서울이 경기의 몇 %야?"
    assert verify_reading(reading("2024년 서울 혼인 건수는 경기 혼인 건수의 몇 퍼센트야?"), PREV, rate_only, parse, ops=True)
    assert not verify_reading(reading("2024년 서울과 경기의 혼인 건수 합계는 몇 %야?"), PREV, rate_only, parse, ops=True)


@pytest.mark.parametrize("standalone", [
    "2024년 서울과 경기의 혼인 건수 합계의 전국 대비 비율은?",
    "2024년 서울과 경기의 혼인 건수 합이 전국 혼인 건수의 몇 퍼센트인가요?",
    "2024년 서울과 경기의 혼인 건수 합이 전국 혼인 건수의 몇 퍼센트예요?",
    "2024년 서울과 경기의 혼인 건수를 합친 값은 전국 혼인 건수의 몇 %야?",
    "2024년 서울과 경기의 혼인 건수 합한 값이 전국에서 차지해?",
])
def test_inflected_calculation_words_pass(standalone):
    """어미가 붙은 계산 낱말도 넘긴다(Fable 검토 3번)."""
    assert verify_reading(reading(standalone), PREV, Q_PERCENT_SIGN, parse, ops=True), reading_fault(
        reading(standalone), PREV, Q_PERCENT_SIGN, parse, ops=True)


def test_the_switch_does_not_open_other_checks():
    """숫자·시도·지표·계산 아닌 낱말은 스위치와 관계없이 그대로 검사한다."""
    q = Q_PERCENT_SIGN
    cases = {
        "2023년 서울과 경기의 혼인 건수 합계는 전국의 몇 %야?": "number:2023",  # 지어낸 연도
        "2024년 서울과 부산의 혼인 건수 합계는 전국의 몇 %야?": "region:",  # 지어낸 시도
        "2024년 서울과 경기의 이혼 건수 합계는 전국 이혼 건수의 몇 %야?": "measure:",  # 이번 질문의 지표(혼인)를 바꿈
        "2024년 서울과 경기의 혼인 건수 합계는 전국 평균의 몇 %야?": "word:평균",  # 계산 낱말이 아닌 새 낱말
    }
    for standalone, why in cases.items():
        fault = reading_fault(reading(standalone), PREV, q, parse, ops=True)
        assert fault is not None and fault.startswith(why), (standalone, fault)


@pytest.mark.parametrize("token", ["합격", "대비책", "비율표", "차지했다고"])
def test_calculation_word_match_is_whole_token(token):
    """'합'·'대비'로 시작하는 다른 낱말은 계산 낱말이 아니다."""
    standalone = f"2024년 서울과 경기의 혼인 건수 {token} 몇 %야?"
    assert reading_fault(reading(standalone), PREV, Q_PERCENT_SIGN, parse, ops=True) == f"word:{token}"


def test_old_checks_are_unchanged_without_the_switch():
    """tests/test_workflow.py의 '태어난 아이' → '출생아' 같은 바꿔 말하기는 여전히 떨어진다."""
    prev = "2025년 경기도에서 태어난 아이는 몇 명이에요?"
    reworded = reading("2025년 경기도 남자 출생아는 몇 명이에요?")
    assert not verify_reading(reworded, prev, "남자는?", parse)
    assert not verify_reading(reworded, prev, "남자는?", parse, ops=True)


# ---------------------------------------------------------------- joint 경로 (classify)

class FakeJudge:
    def __init__(self, turn: TurnStep):
        self.turn = turn

    def understand_turn(self, question, history, previous, previous_result=None):
        return self.turn

    def understand(self, question, previous):
        return UnderstandStep(thought="검색", action="search")


def run(question: str, standalone: str, *, ops: bool) -> dict:
    turn = TurnStep(thought="직전 지역·지표를 이어받아 전국 대비 비율", action="search", relation="follow_up",
                    standalone_question=standalone, use_previous_table=True)
    return classify(question, PREV, "101_DT_1B8000H", None, judge=FakeJudge(turn), parse=parse, interpreter="llm",
                    llm=None, regions_of=None, history=[PREV], previous_result="answered (표: 혼인)",
                    reading_ops=ops)


STANDALONE = "2024년 서울과 경기의 혼인 건수 합이 전국 혼인 건수에서 차지하는 비율은 몇 퍼센트야?"


def test_case_1_percent_sign_keeps_the_follow_up_with_the_switch():
    """① 지표가 있는 이어 묻기: 끄면 원문 새 검색(by none, relation new — 12/9 9bf664f9), 켜면 27B 문장으로 직전 표."""
    off = run(Q_PERCENT_SIGN, STANDALONE, ops=False)
    assert (off["interpreted_by"], off["relation"], off["resolved_question"]) == ("none", "new", Q_PERCENT_SIGN)
    on = run(Q_PERCENT_SIGN, STANDALONE, ops=True)
    assert (on["interpreted_by"], on["relation"], on["reused_table"]) == ("llm", "follow_up", True)
    assert on["resolved_question"] == STANDALONE


def test_case_2_no_measure_stops_gluing_the_questions_with_the_switch():
    """② 지표 없는 이어 묻기: 끄면 직전 질문 + 이번 질문을 이어 붙인 문장(by rule, 12/9 eb2d634c·48038e06)."""
    off = run(Q_NO_MEASURE, STANDALONE, ops=False)
    assert off["interpreted_by"] == "rule" and off["resolved_question"] == f"{PREV} {Q_NO_MEASURE}"
    on = run(Q_NO_MEASURE, STANDALONE, ops=True)
    assert on["interpreted_by"] == "llm" and on["resolved_question"] == STANDALONE


def test_rejected_reading_is_recorded_in_the_trace_either_way():
    """C: 검사 탈락은 스위치와 관계없이 trace에 남는다(27B relation, 이유, 쓴 문장). 통과하면 남기지 않는다."""
    off = run(Q_PERCENT_SIGN, STANDALONE, ops=False)
    notes = [t for t in off["trace"] if t.get("action") == "reading_rejected"]
    assert len(notes) == 1
    assert "relation follow_up" in notes[0]["thought"] and "word:" in notes[0]["thought"]
    assert STANDALONE[:40] in notes[0]["thought"]
    on = run(Q_PERCENT_SIGN, STANDALONE, ops=True)
    assert not [t for t in on["trace"] if t.get("action") == "reading_rejected"]


def test_empty_standalone_is_recorded_as_empty():
    off = run(Q_PERCENT_SIGN, "", ops=True)
    notes = [t for t in off["trace"] if t.get("action") == "reading_rejected"]
    assert notes and "empty" in notes[0]["thought"]


def test_agent_reading_ops_defaults_off(monkeypatch):
    from backend.app.config import agent_reading_ops

    monkeypatch.delenv("AGENT_READING_OPS", raising=False)
    assert agent_reading_ops() is False
    monkeypatch.setenv("AGENT_READING_OPS", "on")
    assert agent_reading_ops() is True
    monkeypatch.setenv("AGENT_READING_OPS", "maybe")
    with pytest.raises(ValueError):
        agent_reading_ops()


def test_build_graph_takes_the_switch():
    import inspect

    from kosis_agent.graph.main_graph import build_graph

    assert inspect.signature(build_graph).parameters["reading_ops"].default is False


def test_particle_left_after_region_name_passes_with_the_switch():
    """시도 이름을 지운 뒤 남는 조사("전국에서" → "에서")는 켜면 넘긴다. 끄면 지금처럼 떨어진다."""
    standalone = reading("2024년 서울과 경기의 혼인 건수 합이 전국에서 차지하는 비율은?")
    assert reading_fault(standalone, PREV, Q_PERCENT_SIGN, parse) == "word:에서,차지하는,비율은"
    assert verify_reading(standalone, PREV, Q_PERCENT_SIGN, parse, ops=True)
    assert verify_reading(reading("2024년 부산에서 혼인 건수는?"), "2024년 서울 혼인 건수 알려줘", "부산은?", parse,
                          ops=True)
