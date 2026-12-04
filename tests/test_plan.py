"""T3-102 agent boundaries: understand only routes clarify / template / search; the table plan (plan_tables) reads the
top first-rerank candidates and picks single / multi_table / decompose. Also the grading of a refused multi-table try."""

from evals.evaluators.agent.tools import final_calls
from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.react import PlanStep
from kosis_agent.graph.step_tools import plan
from kosis_rag.parse.node import parse_query
from kosis_rag.schemas.io import SearchOutput
from kosis_store.log_rows import TOOL_DETAIL

from tests.test_composite import Many, multi_answer
from tests.test_workflow import STAT_LLM, Stat, answered, table


class Planner:
    def __init__(self, step):
        self.step, self.seen = step, None

    def plan(self, question, cards):
        self.seen = cards
        if isinstance(self.step, Exception):
            raise self.step
        return self.step


TOP = ["101_A", "101_B", "101_C"]
TWO = "2024년 출생아 수는? 그리고 2024년 사망자 수는?"


def test_plan_routes_and_falls_back():
    multi = plan("q", TOP, judge=Planner(PlanStep(thought="t", route="multi_table", tables=[2, 1])), parse=parse_query,
                 splitter=None, describe=lambda k: f"카드 {k}")
    assert (multi["route"], multi["plan_keys"], multi["by"]) == ("multi_table", ["101_B", "101_A"], "llm")
    judge = Planner(PlanStep(thought="t", route="decompose"))
    split = plan(TWO, TOP, judge=judge, parse=parse_query, splitter=None, describe=lambda k: f"카드 {k}")
    assert split["route"] == "decompose" and len(split["sub_questions"]) == 2 and judge.seen == [f"카드 {k}" for k in TOP]
    # 분해기가 못 나누면 single, 판단 장애면 규칙 분해(= T3-102 전 동작)
    assert plan("2024년 서울 출생아 수", TOP, judge=judge, parse=parse_query, splitter=None)["route"] == "single"
    broken = plan(TWO, TOP, judge=Planner(RuntimeError("down")), parse=parse_query, splitter=None)
    assert (broken["route"], broken["by"]) == ("decompose", "rule")


def test_plan_does_not_decompose_when_split_is_off():
    """l3 calculation eval (build_graph split=False): no decomposition, rule or 27B; multi_table still allowed."""
    for judge in (Planner(PlanStep(thought="t", route="decompose")), None):
        assert plan(TWO, TOP, judge=judge, parse=parse_query, splitter=None, split_on=False)["route"] == "single"
    multi = plan("q", TOP, judge=Planner(PlanStep(thought="t", route="multi_table", tables=[1, 2])), parse=parse_query,
                 splitter=None, split_on=False)
    assert multi["route"] == "multi_table"

class TogetherSearch:
    """Phase 2 stand-in: 출생 → 101_A (stage 2 reads 101_A + 101_B together), 사망 → 101_C alone."""

    def __init__(self):
        self.questions = []

    def stream(self, inp):
        self.questions.append(inp.question)
        if "출생" in inp.question:
            picked = [table("101_A"), table("101_B")]
            spans = [{"node": "rerank2", "stage2_together": ["101_A", "101_B"]}]
        else:
            picked, spans = [table("101_C")], []
        yield "output", SearchOutput(question=inp.question, route="found", picked=picked, candidates=picked, spans=spans)


def test_a_decomposed_part_uses_the_tables_stage2_reads_together():
    many, stat = Many(multi_answer(["101_A", "101_B"])), Stat({"101_C": answered("101_C")})
    out = build_graph(TogetherSearch(), STAT_LLM, summarize=stat, summarize_many=many).invoke(
        {"messages": [("user", TWO)]})
    first, second = out["sub_questions"]
    assert out["route"] == "decompose" and many.calls == [(first, ["101_A", "101_B"])]
    assert [k for _, k in stat.calls] == ["101_C"] and [r["outcome"] for r in out["sub_results"]] == ["answered"] * 2


def test_a_refused_multi_table_try_then_its_first_table_is_one_attempt():
    refused = {"name": "summarize_stat", "args": {"table_key": "101_A", "table_keys": ["101_A", "101_B"]},
               "result": {"outcome": "refused"}, "status": "ok"}
    alone = {"name": "summarize_stat", "args": {"table_key": "101_A"}, "result": {"outcome": "answered"}, "status": "ok"}
    assert final_calls([refused, alone]) == [alone]
    again = {**alone, "result": {"outcome": "refused"}}
    assert final_calls([again, alone]) == [again, alone]  # 같은 표를 다시 부른 것은 여전히 호출 하나로 센다


def test_the_plan_is_logged_with_its_route_and_split():
    detail, texts = TOOL_DETAIL["plan_tables"]({"tables": TOP}, {"route": "decompose", "by": "llm", "plan_keys": None,
                                                                 "sub_questions": ["a", "b"], "thought": "따로"})
    assert detail["route"] == "decompose" and detail["n_tables"] == 3 and detail["n_sub_questions"] == 2
    assert texts[:2] == ["sub_question 1: a", "sub_question 2: b"]
