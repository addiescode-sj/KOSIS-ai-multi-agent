"""T3-119: decomposition keeps each sub-question's own conditions, and one failing sub-question does not fail the turn.

- split_by_rules: a sub-question with its own period is a complete question. It borrows only from a period-less half of
  the same question, never from another complete question (live run 12/8: 30 of 67 sub-questions got a foreign region,
  sex or projection word, e.g. "제주도 2025년 전국 혼인 건수…").
- multi node: an exception in one sub-question becomes that sub-question's "failed" answer; the others are answered.
"""

import pytest

from kosis_agent.graph.multiquery import split_by_rules
from kosis_agent.graph.state import chat_result
from kosis_rag.parse.node import parse_query

from tests.test_t3118 import FIRST, QUESTION, SECOND, SlowSearch, graph, stat_both


@pytest.mark.parametrize("question, subs", [
    # a region from another complete question ("전국" is a value, not a missing region)
    ("2025년 전국 혼인 건수는 직전 5년(2020~2024년) 평균보다 얼마나 많아? 그리고 2023년 제주도 1인 가구는 몇 가구인가요?",
     ["2025년 전국 혼인 건수는 직전 5년(2020~2024년) 평균보다 얼마나 많아?", "2023년 제주도 1인 가구는 몇 가구인가요?"]),
    # a question over all regions takes no region
    ("2020년 1인가구 비중이 가장 낮은 시도는? 그리고 2020년 서울 합계출산율은 전국보다 얼마나 낮았어?",
     ["2020년 1인가구 비중이 가장 낮은 시도는?", "2020년 서울 합계출산율은 전국보다 얼마나 낮았어?"]),
    # sex and region from another complete question
    ("1985년생 여성 중 2020년까지 결혼한 적 있는 사람의 비율은? 그리고 2008년부터 2018년까지 대전 인구밀도 추이를 보여줘",
     ["1985년생 여성 중 2020년까지 결혼한 적 있는 사람의 비율은?", "2008년부터 2018년까지 대전 인구밀도 추이를 보여줘"]),
    # a projection word from another complete question; three parts
    ("중위 추계에서 65세 이상 인구 구성비는 2025년보다 2050년에 몇 %p 높아져? 그리고 2025년 전국 5인 이상 가구 비중은 얼마나 돼? "
     "그리고 2025년 전국 혼인 중 12월 혼인이 차지하는 비중은?",
     ["중위 추계에서 65세 이상 인구 구성비는 2025년보다 2050년에 몇 %p 높아져?", "2025년 전국 5인 이상 가구 비중은 얼마나 돼?",
      "2025년 전국 혼인 중 12월 혼인이 차지하는 비중은?"]),
])
def test_a_complete_sub_question_keeps_only_its_own_conditions(question, subs):
    assert split_by_rules(question, parse_query).sub_questions == subs


@pytest.mark.parametrize("question, subs", [
    # T3-100: an elided part still takes the conditions it lacks
    ("2024년 서울 출생아 수, 사망자 수는?", ["2024년 서울 출생아 수", "2024년 서울 사망자 수는?"]),
    ("2024년 경기도 출생아 수와 외국인주민 수 알려줘", ["2024년 경기도 출생아 수", "2024년 경기도 외국인주민 수 알려줘"]),
    # two halves of one question: the first has the region, the second the years and "전망"; each takes what it lacks
    ("대구광역시의 1인 가구 수, 65세 이상 고령인구 수는 2025년, 2035년, 2045년에 각각 어떻게 전망되나요?",
     ["2025년, 2035년, 2045년 전망 대구광역시의 1인 가구 수",
      "대구광역시 65세 이상 고령인구 수는 2025년, 2035년, 2045년에 각각 어떻게 전망되나요?"]),
])
def test_an_elided_part_still_shares_the_conditions_it_lacks(question, subs):
    assert split_by_rules(question, parse_query).sub_questions == subs


def test_a_failing_sub_question_leaves_the_other_answered():
    stat = stat_both()
    stat.by_key[SECOND] = RuntimeError("caveat text names numbers that are not periods")
    state = graph(stat, 4).invoke({"messages": [("user", QUESTION)]})
    first, second = state["sub_results"]
    assert (first["outcome"], second["outcome"], second["reason"]) == ("answered", "failed", "error")
    assert state["outcome"] == "answered" and state["active_table"] == FIRST  # the answered part carries the turn
    text = state["messages"][-1].content
    assert first["text"] in text and "처리 중 오류" in text
    assert state["attempts"][-1] == {"key": SECOND, "outcome": "failed", "reason": "error"}
    result = chat_result(state)
    assert not result.no_answer and result.table_key == FIRST


class FailingSearch(SlowSearch):
    def stream(self, inp):
        if "외국인" in inp.question:
            raise ConnectionError("rerank2 down")
        yield from super().stream(inp)


def test_a_failing_sub_question_search_leaves_the_other_answered():
    state = graph(stat_both({}), 4, search=FailingSearch({})).invoke({"messages": [("user", QUESTION)]})
    assert [r["outcome"] for r in state["sub_results"]] == ["answered", "failed"]
    assert state["sub_results"][1]["table_key"] is None and state["outcome"] == "answered"


def test_one_at_a_time_isolates_the_failure_the_same_way():
    stat = stat_both({})
    stat.by_key[FIRST] = RuntimeError("phase 1 down")
    state = graph(stat, 1).invoke({"messages": [("user", QUESTION)]})
    assert [r["outcome"] for r in state["sub_results"]] == ["failed", "answered"] and state["active_table"] == SECOND



def test_the_source_line_of_a_refused_first_part_is_not_a_made_up_number():
    # the grader reads "refused, then another table answered" as an alternate-table attempt and drops the first call's
    # grounds; its refusal and source line ("…orgId=101&tblId=DT_1B8000H…") are still code text, not claims
    from evals.evaluators import agent
    from tests.test_evals_agent import CALC, cells_of, scenario
    from tests.test_workflow import answered, refused, source

    def call(stat):
        return {"name": "summarize_stat", "args": {"table_key": stat.answer.source.tbl_id}, "status": "ok",
                "result": stat.answer.model_dump(mode="json")}

    first, second = refused("101_DT_1B8000H", "class_mismatch"), answered("110_TX_FOREIGN")
    cited = source("101_DT_1B8000H")  # phase 1 cites the table it refused on, as in the live record
    first = first.model_copy(update={"answer": first.answer.model_copy(update={
        "text": f"이 표를 읽어 이 질문을 계산하는 방법을 정하지 못했습니다.\n\n출처: {cited.citation()}", "source": cited})})
    calls = [call(first), call(second)]
    text = f"{first.answer.text}\n\n{second.answer.text}"
    s = scenario(("2025년 경기도 출생아 수 그리고 2024년 경기도 외국인주민 수",
                  {"tools": [{"name": "summarize_stat"}, {"name": "summarize_stat"}]}))
    (row,) = agent.grade_conversation(s, [{"calls": calls, "answer": text, "error": None}], CALC, cells_of)
    assert "1B8000" in first.answer.text  # the citation does carry digits
    assert row["unsupported_numbers"] == []
