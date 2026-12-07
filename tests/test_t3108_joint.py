"""T3-108 이어 묻기 joint 판단(AGENT_UNDERSTAND=joint)과 이번 주제 질문들(topic_questions).

27B는 가짜다: understand_turn이 정해 둔 TurnStep을 돌려주고, 받은 입력을 기록한다. 검사·대체 경로·상태 갱신은 진짜 코드다."""

from __future__ import annotations

import pytest

from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.react import UNDERSTAND_TASK, Judge, TurnStep, UnderstandStep, joint_human
from kosis_agent.graph.state import TOPIC_MAX, new_checkpointer, remember_topic, topic_of
from kosis_agent.graph.step_tools import classify, relation_of
from kosis_rag.parse.node import parse_query as parse
from tests.test_workflow import STAT_LLM, Search, Stat, answered

PREV = "2021년 광주 고용률 알려줘"


class FakeJudge:
    """joint면 understand_turn(정해 둔 TurnStep, None이면 장애), split이면 understand(search)."""

    def __init__(self, turn: TurnStep | None = None):
        self.turn = turn
        self.joint_inputs: list[tuple] = []
        self.split_calls = 0

    def understand_turn(self, question, history, previous, previous_result=None):
        self.joint_inputs.append((question, list(history), previous, previous_result))
        if self.turn is None:
            raise ValueError("broken JSON")
        return self.turn

    def understand(self, question, previous):
        self.split_calls += 1
        return UnderstandStep(thought="검색", action="search")


def run(question: str, judge: FakeJudge, *, history: list[str] | None, previous: str = PREV,
        table: str | None = "101_A") -> dict:
    return classify(question, previous, table, None, judge=judge, parse=parse, interpreter="llm", llm=None,
                    regions_of=None, history=history, previous_result="answered (표: 표 A)")


def follow(standalone: str | None, *, action: str = "search", same: bool = True) -> TurnStep:
    return TurnStep(thought="이어 묻기", action=action, relation="follow_up", standalone_question=standalone,
                    use_previous_table=same)


# ---------------------------------------------------------------- 출력 계약 (관대한 읽기)

def test_turn_step_reads_bad_fields_as_defaults_but_keeps_the_action():
    got = TurnStep.model_validate({"thought": None, "action": "search", "kind": "chat", "missing": "지표: 고용률",
                                   "relation": "maybe", "standalone_question": "null", "use_previous_table": "yes",
                                   "chart_type": "none"})
    assert (got.action, got.kind, got.missing, got.relation, got.standalone_question, got.use_previous_table,
            got.chart_type) == ("search", None, [], None, None, False, None)
    with pytest.raises(ValueError):  # action만 엄격: 판단 전체를 버리고 split 경로로 간다
        TurnStep.model_validate({"action": "answer"})


def test_the_joint_prompt_holds_the_understand_task_verbatim():
    class Model:
        def invoke(self, messages):
            self.messages = messages
            return type("R", (), {"content": '{"action": "search", "relation": "new"}'})()

    model = Model()
    got = Judge(model).understand_turn("인천 인구는?", ["2023년 서울 혼인 건수는?"], "2023년 서울 혼인 건수는?",
                                       "answered (표: 혼인)")
    assert got.relation == "new" and UNDERSTAND_TASK in model.messages[0][1]
    assert model.messages[1][1] == joint_human("인천 인구는?", ["2023년 서울 혼인 건수는?"], "2023년 서울 혼인 건수는?",
                                               "answered (표: 혼인)")
    assert "1. 2023년 서울 혼인 건수는?" in model.messages[1][1] and "직전 결과: answered (표: 혼인)" in model.messages[1][1]


# ---------------------------------------------------------------- classify (joint)

def test_a_measureless_follow_up_is_searched_not_clarified():
    judge = FakeJudge(follow("2021년 광주 여자 고용률 알려줘", action="clarify"))
    out = run("그럼 여자만", judge, history=[PREV])
    assert out["intent"] == "search" and out["resolved_question"] == "2021년 광주 여자 고용률 알려줘"
    assert out["reused_table"] and out["relation"] == "follow_up" and judge.split_calls == 0


def test_the_relative_year_is_computed_by_code_before_the_judge():
    judge = FakeJudge(follow("2020년 광주 고용률 알려줘"))
    out = run("전년은?", judge, history=[PREV])  # T3-114: 전년 = 직전 연도 기준(작년은 오늘 기준)
    assert judge.joint_inputs[0][0] != "전년은?" and "2020" in judge.joint_inputs[0][0]
    assert out["resolved_question"] == "2020년 광주 고용률 알려줘"


def test_an_unchecked_sentence_falls_back_to_the_carried_search():
    judge = FakeJudge(follow("2021년 광주 여자 고용률 2019 알려줘"))  # 질문에 없는 숫자: 검사 탈락
    out = run("그럼 여자만", judge, history=[PREV])
    assert out["resolved_question"] == f"{PREV} 그럼 여자만" and not out["reused_table"]
    assert out["relation"] == "follow_up"  # 코드 판정: 직전 질문을 붙여 찾음


def test_an_old_topic_word_cannot_stand_in_for_this_question():
    # 오래된 턴(4번째 전)의 지표 "혼인"은 빌려 올 수 없다: 직전 확정 질문 + 최근 원문 2개만
    history = ["2020년 대구 혼인 건수", "출생아 수는?", "부산은?", "작년은?"]
    judge = FakeJudge(follow("2019년 부산 혼인 건수는?"))
    out = run("그럼 그거는?", judge, history=history, previous="2019년 부산 출생아 수는?")
    assert out["resolved_question"] != "2019년 부산 혼인 건수는?"


def test_a_new_question_uses_the_users_words():
    judge = FakeJudge(TurnStep(thought="다른 주제", action="search", relation="new",
                               standalone_question="2021년 인천 외국인 주민 수는?"))
    out = run("인천 외국인 주민 수는?", judge, history=[PREV])
    assert out["resolved_question"] == "인천 외국인 주민 수는?" and out["relation"] == "new"


def test_chart_only_without_a_previous_table_is_a_new_question():
    turn = TurnStep(thought="차트", action="search", relation="chart_only", use_previous_table=True, chart_type="line")
    assert run("선으로 그려줘", FakeJudge(turn), history=[PREV])["chart_only"]
    out = run("선으로 그려줘", FakeJudge(turn), history=[PREV], table=None)  # 검색 거절 뒤: 다시 쓸 표 없음
    assert not out["chart_only"] and not out["reused_table"]


def test_template_and_broken_joint_and_no_history():
    greet = TurnStep(thought="인사", action="template", kind="greeting", relation="follow_up")
    assert run("고마워", FakeJudge(greet), history=[PREV])["intent"] == "template"
    broken = FakeJudge(None)  # JSON이 깨짐: 지금 경로(understand → read_turn)
    run("부산은?", broken, history=[PREV])
    assert broken.split_calls == 1
    single = FakeJudge(follow("x"))  # 이전 질문 없음(단일 질문): joint를 부르지 않는다
    run("2024년 서울 출생아 수", single, history=None, previous=None, table=None)
    assert single.joint_inputs == [] and single.split_calls == 1


def test_relation_is_the_codes_final_call():
    assert relation_of({"chart_only": True}, "q") == "chart_only"
    assert relation_of({"reused_table": True, "resolved_question": "q"}, "q") == "follow_up"
    assert relation_of({"resolved_question": "2024년 q"}, "q") == "follow_up"
    assert relation_of({"resolved_question": "q"}, "q") == relation_of({"intent": "clarify"}, "q") == "new"


# ---------------------------------------------------------------- topic_questions (finalize)

def test_remember_topic_follows_the_table_of_rules():
    state = {"topic_questions": ["A"], "question": "B", "relation": "follow_up", "intent": "search"}
    assert remember_topic(state, {"outcome": "answered"})["topic_questions"] == ["A", "B"]
    assert remember_topic({**state, "relation": "new"}, {"outcome": "refused"})["topic_questions"] == ["B"]
    assert "topic_questions" not in remember_topic({**state, "intent": "template"}, {"outcome": "refused"})
    assert "topic_questions" not in remember_topic(state, {"outcome": "clarify"})
    assert "topic_questions" not in remember_topic({**state, "chart_only": True}, {"outcome": "answered"})
    merged = {**state, "relation": "new", "rewritten": True, "rewrite_source": "원래 질문: 통계 좀\n되묻기에 대한 답: 고용률",
              "resolved_question": "2023년 서울 고용률"}
    assert remember_topic(merged, {"outcome": "answered"})["topic_questions"] == ["2023년 서울 고용률"]
    long = {**state, "topic_questions": [str(n) for n in range(TOPIC_MAX)]}
    assert len(remember_topic(long, {"outcome": "answered"})["topic_questions"]) == TOPIC_MAX
    assert topic_of({"active_question": "옛 대화"}) == ["옛 대화"] and topic_of({}) == []


def test_the_graph_keeps_the_topic_and_passes_it_to_the_judge():
    judge = FakeJudge(follow("2021년 부산 고용률 알려줘"))
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    graph = build_graph(search, STAT_LLM, summarize=stat, checkpointer=new_checkpointer(), parse=parse,
                        interpreter="llm", judge=judge, understand="joint")
    config = {"configurable": {"thread_id": "t"}}
    first = graph.invoke({"messages": [("user", PREV)]}, config)
    assert first["topic_questions"] == [PREV] and judge.joint_inputs == []  # 첫 턴: 이전 질문 없음
    second = graph.invoke({"messages": [("user", "부산은?")]}, config)
    assert judge.joint_inputs[0][1] == [PREV] and judge.joint_inputs[0][3].startswith("answered")
    assert second["topic_questions"] == [PREV, "부산은?"] and second["relation"] == "follow_up"
    assert stat.calls[-1] == ("2021년 부산 고용률 알려줘", "101_A")


def test_split_mode_stores_the_topic_but_never_calls_joint():
    judge = FakeJudge(follow("x"))
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    graph = build_graph(search, STAT_LLM, summarize=stat, checkpointer=new_checkpointer(), parse=parse,
                        interpreter="llm", judge=judge)
    config = {"configurable": {"thread_id": "t"}}
    graph.invoke({"messages": [("user", PREV)]}, config)
    out = graph.invoke({"messages": [("user", "인천 외국인 주민 수는?")]}, config)
    assert judge.joint_inputs == [] and out["topic_questions"] == ["인천 외국인 주민 수는?"]
    with pytest.raises(ValueError):
        build_graph(search, STAT_LLM, summarize=stat, parse=parse, understand="both")
