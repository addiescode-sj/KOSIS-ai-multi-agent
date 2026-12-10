"""T3-125 structured LLM split: op decided by code, out-of-scope and dependent parts checked by code (no LLM)."""

import pytest

from kosis_agent.graph.multiquery import LLMSplit, split_question, structure
from kosis_rag.parse.node import parse_query


def got(subs, out=(), deps=()):
    return LLMSplit(sub_questions=list(subs), out_of_scope=list(out), depends_on=list(deps))


@pytest.mark.parametrize("question, subs, op", [
    # the LLM dropped the calculation word: the op comes from the question
    ("2024년 대구 외국인주민 수가 출생아 수의 몇 배야?", ["2024년 대구 외국인주민 수", "2024년 대구 출생아 수"], "ratio"),
    # the LLM kept the calculation as a third part: it becomes the op
    ("2024년 경기도 외국인주민 수는? 그리고 2024년 경기도 출생아 수는? 둘의 차이는?",
     ["2024년 경기도 외국인주민 수는?", "2024년 경기도 출생아 수는?", "2024년 경기도 외국인주민 수와 출생아 수의 차이는?"], "diff"),
    # the calculation word stuck to a part: stripped off
    ("2022년 인천 1인 가구 수랑 외국인주민 수 합치면 몇이야?", ["2022년 인천 1인 가구 수", "2022년 인천 외국인주민 수 합치면"], "sum"),
])
def test_the_op_is_decided_by_code_not_by_the_llm(question, subs, op):
    done = structure(got(subs), question, parse_query)
    assert done is not None and len(done[0]) == 2 and done[1] == op
    assert not any("차이" in s or "합치" in s for s in done[0])


def test_an_out_of_scope_part_may_use_new_words_but_no_measure():
    question = "2023년 제주 1인 가구 수랑 제주 여행 코스 알려줘"
    assert structure(got(["2023년 제주 1인 가구 수", "제주 여행 코스는 뭐가 있어?"], [False, True]), question, parse_query)
    assert structure(got(["2023년 제주 1인 가구 수", "제주 여행 코스는 뭐가 있어?"]), question, parse_query) is None
    # the label cannot smuggle a statistics question past the word check
    assert structure(got(["2023년 제주 1인 가구 수", "제주 출생아 수"], [False, True]), question, parse_query) is None


def test_a_dependent_part_needs_a_rank_word_and_reference_words_only():
    question = "2024년 출생아 수가 가장 많은 시도의 외국인주민 수는?"
    done = structure(got(["2024년 출생아 수가 가장 많은 시도", "2024년 그 시도의 외국인주민 수"], deps=[None, 0]), question, parse_query)
    assert done is not None and done[2] == [None, 0]
    # no rank word in the question: no dependency
    assert structure(got(["2024년 출생아 수", "2024년 그 시도의 외국인주민 수"], deps=[None, 0]),
                     "2024년 출생아 수와 외국인주민 수", parse_query) is None
    # a later index is not allowed
    assert structure(got(["2024년 출생아 수가 가장 많은 시도", "2024년 그 시도의 외국인주민 수"], deps=[1, None]), question, parse_query) is None


def test_parts_of_one_measure_are_one_table_comparison():
    assert structure(got(["2020년 서울 출생아 수", "2024년 서울 출생아 수"]), "2020년과 2024년 서울 출생아 수 차이는?", parse_query) is None


def test_the_graph_splitter_keeps_a_dependent_turn_whole():
    question = "2024년 출생아 수는 몇 명이고 그 수가 가장 많은 시도의 외국인주민 수는?"  # deferred by the rules (connective ending)
    reader = lambda q: got(["2024년 출생아 수가 가장 많은 시도", "2024년 그 시도의 외국인주민 수"], deps=[None, 0])  # noqa: E731
    split = split_question(question, parse_query, reader)
    assert split.by != "llm" and len(split.sub_questions) == 1
