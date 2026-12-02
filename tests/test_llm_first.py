"""T3-95: llm mode reads every follow-up with the LLM first (no rule filter); code still checks it and computes years."""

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


def read(question, llm):
    return read_turn(question, active_table="T", active_question=PREV, parse=parse_query, mode="llm", llm=llm)


def test_llm_reads_turns_the_rules_used_to_decide():
    # "부산은?" was a rule carry-over; now the LLM reads it (and its sentence passes the code check)
    llm = FakeLLM(LLMReading(standalone_question="2024년 부산 출생아 수 알려줘", use_previous_table=True))
    r = read("부산은?", llm)
    assert llm.calls == [(PREV, "부산은?")]
    assert (r.use_previous_table, r.resolved_question, r.by) == (True, "2024년 부산 출생아 수 알려줘", "llm")


def test_relative_year_is_computed_by_code_before_the_llm():
    llm = FakeLLM(LLMReading(standalone_question="2023년 서울 출생아 수 알려줘", use_previous_table=True))
    r = read("작년은?", llm)
    assert llm.calls == [(PREV, "2023년은?")]  # the LLM never computes the year
    assert r.resolved_question == "2023년 서울 출생아 수 알려줘" and r.use_previous_table


def test_measure_change_searches_again_with_the_carried_sentence():
    llm = FakeLLM(LLMReading(standalone_question="2024년 서울 사망자 수 알려줘", use_previous_table=False))
    out = classify("사망자 수는?", PREV, "T", None, judge=None, parse=parse_query, interpreter="llm", llm=llm,
                   splitter=None, steps="b", regions_of=None)
    assert (out["reused_table"], out["resolved_question"]) == (False, "2024년 서울 사망자 수 알려줘")
    assert out["trace"][-1]["action"] == "search_again" and out["trace"][-1]["by"] == "llm"


def test_region_compare_sentence_passes_the_check():
    llm = FakeLLM(LLMReading(standalone_question="2024년 서울과 부산 출생아 수 비교해줘", use_previous_table=True))
    r = read("부산이랑 비교해줘", llm)
    assert r.use_previous_table and r.resolved_question == "2024년 서울과 부산 출생아 수 비교해줘"


def test_invented_condition_is_dropped_to_a_fresh_search():
    llm = FakeLLM(LLMReading(standalone_question="2024년 대구 출생아 수 알려줘", use_previous_table=True))
    r = read("부산은?", llm)
    assert (r.use_previous_table, r.resolved_question, r.by) == (False, "부산은?", "none")


def test_llm_outage_falls_back_to_the_rules():
    r = read("부산은?", FakeLLM(error=RuntimeError("down")))
    assert (r.use_previous_table, r.by) == (True, "rule") and "부산" in r.resolved_question
    assert read("부산은?", None).by == "rule"
