"""T3-72 그래프 연결: rewrite_queries 툴을 턴당 한 번 부르고, 검사를 통과한 문장만 검색 · 계산 단계에서 원문을 대체한다.

오프라인 테스트다. 실전 1 · 2는 tests/test_workflow.py의 가짜, 재작성 모델은 정해 둔 QueriesStep을 돌려주는 가짜를 쓴다.
확인하는 것:
- rewrite_mode off(기본)면 재작성 모델을 부르지 않는다
- both: 검색은 검색용 문장, 실전 1은 계산용 문장을 받는다. search · calc: 그 단계만 대체한다
- 검사에 걸린 문장은 버리고 그 단계만 원문을 쓴다(trace에 이유)
- 다음 턴으로는 재작성 문장이 아니라 원래 질문이 넘어간다
- 이어 묻는 턴: 원문 + 직전 질문을 넘기고, 검사에 걸리면 이월 해석 문장을 쓴다
- 켜져 있으면 검색 거절 뒤 재작성 · 재검색을 하지 않는다
"""

from datetime import date

import pytest

from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.react import QueriesStep, UnderstandStep
from kosis_agent.graph.state import chat_result, new_checkpointer
from tests.test_react import FakeJudge, RefuseThenFind
from tests.test_workflow import STAT_LLM, Search, Stat, answered

LAST = date.today().year - 1
QUESTION = "작년 서울에서 태어난 아기 수"
SEARCH_Q = f"{LAST}년 서울 출생아 수"
CALC_Q = f"{LAST}년 서울 출생아 수는 몇 명인가요?"


class Rewriter:
    """27B 대신: 정해 둔 QueriesStep을 차례로 돌려준다. (질문, 직전 질문)을 기록한다."""

    def __init__(self, *steps):
        self.steps, self.seen = list(steps), []

    def rewrite_queries(self, question, today, previous=None):
        self.seen.append((question, previous))
        return self.steps.pop(0) if len(self.steps) > 1 else self.steps[0]


def both():
    return Rewriter(QueriesStep(thought=f"작년={LAST}", search_query=SEARCH_Q, calc_query=CALC_Q))


def run(mode, rewriter, question=QUESTION, **kw):
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    graph = build_graph(search, STAT_LLM, summarize=stat, rewriter=rewriter, rewrite_mode=mode, **kw)
    return graph.invoke({"messages": [("user", question)]}), search, stat


def test_off_is_the_default_and_never_calls_the_rewriter():
    rewriter = both()
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    out = build_graph(search, STAT_LLM, summarize=stat, rewriter=rewriter).invoke({"messages": [("user", QUESTION)]})
    assert rewriter.seen == [] and search.questions == [QUESTION] and stat.calls == [(QUESTION, "101_A")]
    assert all(s["step"] != "queries" for s in out["trace"])


def test_both_replaces_the_search_and_the_calculation_sentence():
    rewriter = both()
    out, search, stat = run("both", rewriter)
    assert rewriter.seen == [(QUESTION, None)]  # 턴당 한 번, 새 질문이라 직전 질문 없음
    assert search.questions == [SEARCH_Q] and stat.calls == [(CALC_Q, "101_A")]
    assert out["search_question"] == SEARCH_Q and out["calc_question"] == CALC_Q
    assert out["resolved_question"] == QUESTION and out["active_question"] == QUESTION  # 다음 턴으로는 원래 질문
    (made,) = [s for s in out["trace"] if s["step"] == "queries"]
    assert made["action"] == "rewritten" and made["by"] == "llm"
    result = chat_result(out)
    assert result.search_question == SEARCH_Q and result.calc_question == CALC_Q


def test_search_mode_keeps_the_original_for_the_calculation():
    out, search, stat = run("search", both())
    assert search.questions == [SEARCH_Q] and stat.calls == [(QUESTION, "101_A")] and out["calc_question"] is None


def test_calc_mode_keeps_the_original_for_the_search():
    out, search, stat = run("calc", both())
    assert search.questions == [QUESTION] and stat.calls == [(CALC_Q, "101_A")] and out["search_query"] is None


def test_a_sentence_that_breaks_a_condition_is_dropped_for_that_stage_only():
    rewriter = Rewriter(QueriesStep(thought="연도 틀림", search_query=f"{LAST - 3}년 서울 출생아 수", calc_query=CALC_Q))
    out, search, stat = run("both", rewriter)
    assert search.questions == [QUESTION] and stat.calls == [(CALC_Q, "101_A")]
    (made,) = [s for s in out["trace"] if s["step"] == "queries"]
    assert "search 버림(year)" in made["thought"]


def test_without_a_rewriter_every_stage_keeps_the_original():
    out, search, stat = run("both", None)
    assert search.questions == [QUESTION] and stat.calls == [(QUESTION, "101_A")]
    (made,) = [s for s in out["trace"] if s["step"] == "queries"]
    assert made["action"] == "original" and made["by"] == "none"


def test_a_follow_up_turn_sends_the_previous_question_and_falls_back_to_the_carried_sentence():
    first, good = "2024년 서울 출생아 수", "2024년 부산 출생아 수는 몇 명인가요?"
    rewriter = Rewriter(QueriesStep(thought="그대로"),
                        QueriesStep(thought="지역만 부산", calc_query=good),
                        QueriesStep(thought="연도 틀림", calc_query="2023년 부산 출생아 수는 몇 명인가요?"))
    judge = FakeJudge(understand=UnderstandStep(thought="검색", action="search"))
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    graph = build_graph(search, STAT_LLM, summarize=stat, judge=judge, rewriter=rewriter, rewrite_mode="both",
                        checkpointer=new_checkpointer())
    config = {"configurable": {"thread_id": "t"}}
    graph.invoke({"messages": [("user", first)]}, config)
    second = graph.invoke({"messages": [("user", "그 표에서 부산은?")]}, config)
    assert second["reused_table"] and rewriter.seen[1] == ("그 표에서 부산은?", first)
    assert stat.calls[-1] == (good, "101_A") and search.questions == [first]  # 검색은 건너뜀
    third = graph.invoke({"messages": [("user", "그 표에서 대구는?")]}, config)
    assert third["calc_question"] is None and stat.calls[-1][0] == third["resolved_question"]  # 이월 해석 문장으로


def test_a_refusal_is_not_rewritten_and_searched_again_when_rewriting_is_on():
    judge = FakeJudge(understand=UnderstandStep(thought="검색", action="search"))
    search = RefuseThenFind("no_item", ["101_A"])
    graph = build_graph(search, STAT_LLM, summarize=Stat({"101_A": answered("101_A")}), judge=judge, rewriter=both(),
                        rewrite_mode="both")
    out = graph.invoke({"messages": [("user", QUESTION)]})
    assert search.questions == [SEARCH_Q] and out["outcome"] == "refused" and "rewrite" not in judge.calls


def test_an_unknown_mode_is_an_error():
    with pytest.raises(ValueError):
        build_graph(Search(["101_A"]), STAT_LLM, summarize=Stat({}), rewrite_mode="always")

def test_a_decomposed_turn_whose_parts_find_one_table_asks_the_calculation_sentence():
    """T3-102 표 계획이 decompose로 나눴는데 하위 질문이 모두 같은 표를 찾으면 한 번에 묻는다: 그때도 계산용 재작성
    문장을 쓴다(단일 경로 statistics와 같음). 전에는 원문으로 물어 재작성이 빠졌다(12/3, "2008년에 비해 … 늘었어")."""
    two = "2024년 출생아 수는? 그리고 2024년 사망자 수는?"
    calc = "2024년 출생아 수와 2024년 사망자 수는 각각 몇 명인가요?"
    rewriter = Rewriter(QueriesStep(thought="t", search_query="", calc_query=calc))
    out, search, stat = run("calc", rewriter, question=two)
    assert out["route"] == "decompose" and stat.calls == [(calc, "101_A")]
