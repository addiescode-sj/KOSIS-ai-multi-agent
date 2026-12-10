"""T3-95: llm mode reads every follow-up with the LLM first (no rule filter); code still checks it and computes years."""

from datetime import date

from kosis_agent.graph.context import LLMReading, read_turn
from kosis_agent.graph.step_tools import classify
from kosis_rag.parse.node import parse_query

PREV = "2024년 서울 출생아 수 알려줘"


class FakeLLM:
    def __init__(self, reading=None, error=None):
        self.reading, self.error, self.calls = reading, error, []

    def __call__(self, previous, question):
        self.calls.append((previous, question))
        if self.error:
            raise self.error
        return self.reading


def read(question, llm, today=None):
    return read_turn(question, active_table="T", active_question=PREV, parse=parse_query, mode="llm", llm=llm,
                     today=today)


def test_llm_reads_turns_the_rules_used_to_decide():
    # "부산은?" was a rule carry-over; now the LLM reads it (and its sentence passes the code check)
    llm = FakeLLM(LLMReading(standalone_question="2024년 부산 출생아 수 알려줘", use_previous_table=True))
    r = read("부산은?", llm)
    assert llm.calls == [(PREV, "부산은?")]
    assert (r.use_previous_table, r.resolved_question, r.by) == (True, "2024년 부산 출생아 수 알려줘", "llm")


def test_relative_year_is_computed_by_code_before_the_llm():
    llm = FakeLLM(LLMReading(standalone_question="2023년 서울 출생아 수 알려줘", use_previous_table=True))
    r = read("전년은?", llm)  # T3-114: 전년 = 직전 질문 연도 기준
    assert llm.calls == [(PREV, "2023년은?")]  # the LLM never computes the year
    assert r.resolved_question == "2023년 서울 출생아 수 알려줘" and r.use_previous_table


def test_last_year_counts_from_today_not_from_the_previous_question():
    # T3-114: 작년 = 오늘(STAT_TODAY) 기준. 직전 질문이 2024년이어도 오늘이 2026년이면 2025년
    llm = FakeLLM(LLMReading(standalone_question="2025년 서울 출생아 수 알려줘", use_previous_table=True))
    r = read("작년은?", llm, today=date(2026, 12, 7))
    assert llm.calls == [(PREV, "2025년은?")]
    assert r.resolved_question == "2025년 서울 출생아 수 알려줘"


def test_measure_change_searches_again_with_the_carried_sentence():
    llm = FakeLLM(LLMReading(standalone_question="2024년 서울 사망자 수 알려줘", use_previous_table=False))
    out = classify("사망자 수는?", PREV, "T", None, judge=None, parse=parse_query, interpreter="llm", llm=llm,
                   regions_of=None)
    assert (out["reused_table"], out["resolved_question"]) == (False, "2024년 서울 사망자 수 알려줘")
    assert out["trace"][-1]["action"] == "search_again" and out["trace"][-1]["by"] == "llm"


def test_region_compare_sentence_passes_the_check():
    llm = FakeLLM(LLMReading(standalone_question="2024년 서울과 부산 출생아 수 비교해줘", use_previous_table=True))
    r = read("부산이랑 비교해줘", llm)
    assert r.use_previous_table and r.resolved_question == "2024년 서울과 부산 출생아 수 비교해줘"


def test_invented_condition_is_dropped_to_a_carried_search():
    # the LLM made up 대구: its sentence is dropped; the short follow-up searches with the previous question in front
    llm = FakeLLM(LLMReading(standalone_question="2024년 대구 출생아 수 알려줘", use_previous_table=True))
    r = read("부산은?", llm)
    assert (r.use_previous_table, r.resolved_question, r.by) == (False, f"{PREV} 부산은?", "rule")


def test_new_question_with_a_measure_is_not_carried_when_the_reading_is_dropped():
    llm = FakeLLM(LLMReading(standalone_question="2024년 대구 혼인 건수", use_previous_table=False))
    r = read("인천 혼인 건수는?", llm)
    assert (r.resolved_question, r.by) == ("인천 혼인 건수는?", "none")


def test_reference_words_keep_the_previous_table_even_for_a_new_measure():
    llm = FakeLLM(LLMReading(standalone_question="2024년 서울 합계출산율 알려줘", use_previous_table=False))
    r = read("그 표에서 합계출산율 알려줘", llm)
    assert r.use_previous_table and r.resolved_question == "2024년 서울 합계출산율 알려줘"


def test_same_year_words_and_several_regions_are_carried_by_code():
    llm = FakeLLM(LLMReading(standalone_question="2024년 부산 남자 출생아 수 알려줘", use_previous_table=True))
    read("그해 부산 남자는?", llm)
    assert llm.calls == [(PREV, "2024년 부산 남자는?")]
    # LLM down: the rules carry two regions into the previous sentence
    r = read("서울과 부산은?", None)
    assert r.use_previous_table and r.resolved_question == "2024년 서울특별시, 부산광역시 출생아 수 알려줘"


def test_clarify_with_a_measure_word_goes_to_search():
    from kosis_agent.graph.react import UnderstandStep

    class Judge:
        def understand(self, question, previous):
            return UnderstandStep(thought="범위 모름", action="clarify", missing=["지역", "기간"])

    out = classify("인구", None, None, None, judge=Judge(), parse=parse_query, interpreter="llm", llm=None,
                   regions_of=None)
    assert out["intent"] == "search" and out["trace"][-1]["thought"] == "지표 낱말이 있는 clarify → 검색"
    out = classify("통계 좀 보여줘", None, None, None, judge=Judge(), parse=parse_query, interpreter="llm", llm=None,
                   regions_of=None)
    assert out["intent"] == "clarify"
    # a spelled-out question without a measure word searches too (the gate refuses when no table fits)
    out = classify("해외로 나가서 안 돌아오는 사람이 얼마나 돼?", None, None, None, judge=Judge(), parse=parse_query,
                   interpreter="llm", llm=None, regions_of=None)
    assert out["intent"] == "search" and out["trace"][-1]["thought"] == "풀어 쓴 질문의 clarify → 검색"


def test_llm_outage_falls_back_to_the_rules():
    r = read("부산은?", FakeLLM(error=RuntimeError("down")))
    assert (r.use_previous_table, r.by) == (True, "rule") and "부산" in r.resolved_question
    assert read("부산은?", None).by == "rule"


def test_reading_that_drops_the_asked_measure_is_dropped():
    # T3-101: the asked measure (이혼) was replaced by the previous one (혼인): the code drops the reading
    llm = FakeLLM(LLMReading(standalone_question="2024년 서울 혼인 건수 알려줘", use_previous_table=True))
    r = read_turn("이혼 건수는?", active_table="T", active_question="2024년 서울 출생아 수와 혼인 건수 알려줘",
                  parse=parse_query, mode="llm", llm=llm)
    assert r.by != "llm" and r.resolved_question != "2024년 서울 혼인 건수 알려줘"
