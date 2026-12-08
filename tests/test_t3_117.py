"""T3-117(STAT_ANSWER_PICK): 실전 1이 답 문장을 쓰기 전에 고른 핵심 수치를 종합이 받아 쓰고, 강등 사유를 trace에 남긴다.

오프라인 테스트다. 실전 1 결과는 StatOutput 모양으로 새로 쓴 것이다(평가 골든 아님). 확인하는 것:
- span "answer_pick"이 적용됐고(pick.applied) 그 fact가 답 문장에 인용됐을 때만 그 id를 핵심 수치로 쓴다
- 그때 pick_key_fact(8B)는 부르지 않는다. 적용 안 됨(shadow·off·실패)이면 이전처럼 부른다
- verify.reasons가 있으면 trace에 compose_check로 남고, 없으면(off) trace가 이전과 같다
"""

from kosis_agent.graph.react import KeyFactStep
from kosis_agent.graph.step_tools import compose_reasons, picked_key
from kosis_ai.schemas import Fact, FactPart, StatAnswer, StatResult, TextPart
from kosis_chat.schemas.io import StatOutput

from tests.test_key_fact import FakeJudge
from tests.test_workflow import STAT_LLM, Search, Stat, source


def two_facts(spans: list[dict]) -> StatOutput:
    facts = [Fact(id="f1", value=100.0, source_ref="A|T1|11|2023", unit="명", period="2023"),
             Fact(id="f2", value=120.0, source_ref="A|T1|11|2024", unit="명", period="2024"),
             Fact(id="f3", value=20.0, derivation="f2 - f1", round=0, unit="명")]
    parts = [TextPart(text="2024년은 2023년보다 "), FactPart(fact_id="f3"), TextPart(text=" 늘어 "), FactPart(fact_id="f2"),
             TextPart(text="입니다.")]
    answer = StatAnswer(outcome="answered", text="2024년은 2023년보다 20명 늘어 120명입니다.\n\n출처: x",
                        result=StatResult(facts=facts), parts=parts, source=source("101_A"))
    return StatOutput(answer=answer, spans=spans)


def pick_span(key: str, applied: bool) -> dict:
    return {"name": "answer_pick", "status": "ok", "attributes": {"pick.key": key, "pick.applied": applied}}


VERIFY = {"name": "verify", "status": "error", "attributes": {"verify.reasons": "빠진 사실: {f1}"}}


def run(stat_out: StatOutput, judge):
    from kosis_agent.graph.main_graph import build_graph

    graph = build_graph(Search(["101_A"]), STAT_LLM, summarize=Stat({"101_A": stat_out}), key_judge=judge)
    return graph.invoke({"messages": [("user", "2024년 서울 출생아 수는 전년보다 얼마나 늘었어")]})


def test_picked_key_needs_an_applied_pick_that_the_sentence_cites():
    answer = two_facts([]).answer.model_dump(mode="json")
    assert picked_key([pick_span("f3", True)], answer) == "f3"
    assert picked_key([pick_span("f3", False)], answer) is None  # shadow
    assert picked_key([pick_span("f9", True)], answer) is None  # not cited (a fallback or renumbered answer)
    assert picked_key([], answer) is None


def test_compose_reasons_reads_only_recorded_reasons():
    assert compose_reasons([VERIFY, {"name": "verify", "status": "ok", "attributes": {}}]) == ["빠진 사실: {f1}"]
    assert compose_reasons([]) == []


def test_the_graph_uses_phase_1_pick_and_skips_the_judge():
    judge = FakeJudge(KeyFactStep(thought="", fact=1))
    out = run(two_facts([pick_span("f3", True), VERIFY]), judge)
    assert out["key_fact_id"] == "f3" and not judge.seen
    assert [s["by"] for s in out["trace"] if s["step"] == "key_fact"] == ["phase1"]
    (check,) = [s for s in out["trace"] if s["step"] == "compose_check"]
    assert "빠진 사실" in check["thought"]


def test_without_an_applied_pick_the_judge_picks_as_before():
    judge = FakeJudge(KeyFactStep(thought="차이", fact=1))
    out = run(two_facts([pick_span("f3", False)]), judge)
    assert out["key_fact_id"] == "f3" and len(judge.seen) == 1  # cards in cited order: f3 first
    assert [s["by"] for s in out["trace"] if s["step"] == "key_fact"] == ["llm"]
    assert all(s["step"] != "compose_check" for s in out["trace"])
