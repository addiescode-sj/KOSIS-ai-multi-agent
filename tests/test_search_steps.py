"""T3-60: 검색을 후보 몫(parse … rerank1, retrieve_candidates 툴)과 고르기 몫(rerank2 → gate, search_tables 툴)으로 나눠 돌고,
understand 판단과 동시에 후보 몫을 미리 돌리는지. T3-70: 미리 검색도 retrieve_candidates 툴 호출로 남는지.
오프라인 가짜 노드(graph_nodes를 바꿔 끼움)."""

import pytest

from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.react import UnderstandStep
from kosis_agent.retrieval import search_steps
from kosis_agent.retrieval.search_steps import SearchSteps
from tests.test_workflow import STAT_LLM, Stat, answered

THREAD = {"configurable": {"thread_id": "t"}}


class FakeResources:
    sigungu = None
    stage2_llm = None


class SplitSearch:
    """SearchModule 자리: resources와 k만 있다. 노드는 graph_nodes를 바꿔 끼운 가짜."""

    def __init__(self):
        self.resources = FakeResources()

    def k(self, requested):
        return requested or 5


def fake_nodes(log: list, route: str = "refuse"):
    def node(name):
        def run(state):
            log.append((name, state.question))
            update = {"trace": {name: {"seconds": 0.0}}}
            if name == "gate":
                update.update(route=route, refusal_reason="out_of_scope" if route == "refuse" else None)
            return update
        return run

    names = ["parse", "condition", "embed", "retrieve_dense", "retrieve_bm25", "fuse", "rerank1", "rerank2", "gate"]
    return {name: node(name) for name in names}


@pytest.fixture
def log(monkeypatch):
    calls: list = []
    monkeypatch.setattr(search_steps, "graph_nodes", lambda resources, k: fake_nodes(calls))
    return calls


def names(log):
    return [name for name, _ in log]


class Template:
    """understand 판단 가짜: 매 턴 template(인사)."""

    def understand(self, question, previous):
        return UnderstandStep(thought="인사", action="template", kind="greeting")


def candidates(steps: SearchSteps, question: str, config: dict | None = None) -> None:
    """candidates 노드가 하는 일: 미리 찾은 같은 질문이 있으면 그것을, 없으면 후보 몫을 돈다(retrieve_candidates 툴 몸통)."""
    if not steps.use_prefetched(question, config):
        steps.collect(question, config)


def ahead(steps: SearchSteps, question: str, config: dict | None = None) -> None:
    """understand 노드가 하는 미리 검색 (툴 몸통 = collect(prefetch=True))."""
    steps.prefetch(question, config, lambda: steps.collect(question, config, prefetch=True))


def test_candidates_run_up_to_rerank1_and_the_tool_runs_rerank2_and_gate(log):
    steps = SearchSteps(SplitSearch())
    candidates(steps, "서울 인구")
    assert set(names(log)) == {"parse", "condition", "embed", "retrieve_dense", "retrieve_bm25", "fuse", "rerank1"}
    assert names(log)[0] == "parse" and names(log)[-1] == "rerank1"
    log.clear()
    out = steps.rerank_and_gate("서울 인구")
    assert names(log) == ["rerank2", "gate"] and out.route == "refuse"
    assert [s["node"] for s in out.spans][-2:] == ["rerank2", "gate"] and out.spans[0]["node"] == "parse"


def test_the_tool_without_candidates_runs_the_whole_search(log):
    out = SearchSteps(SplitSearch()).rerank_and_gate("서울 인구")  # multi 노드처럼 후보 몫 없이 툴만 부른 경우
    assert names(log)[0] == "parse" and names(log)[-2:] == ["rerank2", "gate"] and out.question == "서울 인구"


def test_candidates_are_kept_per_conversation(log):
    steps = SearchSteps(SplitSearch())
    candidates(steps, "서울 인구", {"configurable": {"thread_id": "a"}})
    assert steps.take("서울 인구", {"configurable": {"thread_id": "b"}}) is None
    assert steps.take("서울 인구", {"configurable": {"thread_id": "a"}}) is not None


def test_the_graph_finds_candidates_once_and_closes_search_tables_once(log):
    graph = build_graph(SplitSearch(), STAT_LLM, summarize=Stat({"101_A": answered("101_A")}))
    out = graph.invoke({"messages": [("user", "2024년 서울 출생아 수")]}, config=THREAD)
    assert names(log).count("parse") == 1 and names(log)[-2:] == ["rerank2", "gate"]
    assert out["outcome"] == "refused" and out["search"].route == "refuse"
    assert out["search_question"] == "2024년 서울 출생아 수"
    assert [t["step"] for t in out["trace"]][-1] == "verify"  # search 노드가 남기는 검수 단계는 그대로


def test_a_new_question_uses_the_prefetched_candidates(log):
    graph = build_graph(SplitSearch(), STAT_LLM, summarize=Stat({"101_A": answered("101_A")}), prefetch=True)
    out = graph.invoke({"messages": [("user", "2024년 서울 출생아 수")]}, config=THREAD)
    assert names(log).count("parse") == 1  # understand와 동시에 한 번 찾고, candidates는 그 결과를 씀
    assert names(log)[-2:] == ["rerank2", "gate"] and out["outcome"] == "refused"


def test_a_template_turn_settles_the_prefetch_without_calling_the_tool(log):
    graph = build_graph(SplitSearch(), STAT_LLM, summarize=Stat({}), prefetch=True, judge=Template())
    out = graph.invoke({"messages": [("user", "안녕하세요")]}, config=THREAD)
    assert out["intent"] == "template" and "rerank2" not in names(log)  # search_tables(고르기 몫)는 돌지 않음
    assert names(log)[-1] == "rerank1"  # 미리 검색은 끝나기를 기다렸다 버림(settle)


def test_an_unused_prefetch_is_settled_and_searched_again(log):
    steps = SearchSteps(SplitSearch())
    config = {"configurable": {"thread_id": "a"}}
    ahead(steps, "심심해", config)
    steps.settle(config)
    assert names(log)[-1] == "rerank1" and steps._prefetched == {}
    candidates(steps, "심심해", config)  # 버린 뒤에는 다시 찾는다
    assert names(log).count("parse") == 2


def test_a_failed_prefetch_is_searched_again(monkeypatch):
    calls: list = []
    nodes = fake_nodes(calls)
    first = nodes["parse"]
    state = {"n": 0}

    def flaky(s):
        state["n"] += 1
        if state["n"] == 1:
            raise RuntimeError("vector store down")
        return first(s)

    nodes["parse"] = flaky
    monkeypatch.setattr(search_steps, "graph_nodes", lambda resources, k: nodes)
    steps = SearchSteps(SplitSearch())
    ahead(steps, "서울 인구")
    candidates(steps, "서울 인구")
    assert names(calls)[-1] == "rerank1" and steps.take("서울 인구") is not None


# ---------------------------------------------------------------- T3-70: 후보 검색도 툴 호출로 남는다

from evals.evaluators.agent.steps import step_record  # noqa: E402
from evals.runners import agent as runner  # noqa: E402
from evals.schemas import AgentScenario  # noqa: E402


def _record(graph, question: str) -> dict:
    s = AgentScenario.model_validate({"sid": "s1", "turns": [{"question": question, "expect": {}}]})
    (record,) = runner.run(graph, [s])[("s1", 0)]
    return record


def test_a_used_prefetch_is_one_retrieve_candidates_call(log):
    graph = build_graph(SplitSearch(), STAT_LLM, summarize=Stat({}), prefetch=True)
    record = _record(graph, "2024년 서울 출생아 수")
    calls = [c for c in record["calls"] if c["name"] == "retrieve_candidates"]
    assert len(calls) == 1 and calls[0]["result"]["prefetch"] is True  # candidates 노드는 툴을 다시 부르지 않음
    assert step_record(record["calls"])["wasted_candidates"] == 0


def test_an_unused_prefetch_stays_in_the_turn_record_as_a_wasted_call(log):
    graph = build_graph(SplitSearch(), STAT_LLM, summarize=Stat({}), prefetch=True, judge=Template())
    record = _record(graph, "안녕하세요")
    assert [c["name"] for c in record["calls"]].count("retrieve_candidates") == 1
    assert step_record(record["calls"]) == {"step_calls": {"classify_question": 1, "retrieve_candidates": 1},
                                            "wasted_candidates": 1, "classify_intent": "template",
                                            "classify_relation": "new", "plan_route": None}
