"""T3-28 multi-query: split a turn that needs several tables, answer each part, combine numbers in code."""

import json
from pathlib import Path

import pytest

from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.multiquery import LLMSplit, split_by_rules, split_question, verify_split
from kosis_agent.graph.state import chat_result
from kosis_agent.services.combine import combine, combine_text
from kosis_ai.schemas import Fact, FactPart, StatAnswer, StatResult
from kosis_chat.schemas.io import StatOutput
from kosis_rag.parse.node import parse_query
from kosis_rag.schemas.io import SearchOutput

from tests.test_workflow import STAT_LLM, Stat, answered, refused, source, table

CALC = Path(__file__).resolve().parents[1] / "evals" / "datasets" / "calculation_golden.jsonl"


@pytest.mark.parametrize("question, subs, op", [
    ("2024년 경기도 출생아 수와 외국인주민 수 알려줘", ["2024년 경기도 출생아 수", "2024년 경기도 외국인주민 수 알려줘"], None),
    ("2024년 서울 출생아 수, 사망자 수는?", ["2024년 서울 출생아 수", "2024년 서울 사망자 수는?"], None),
    ("2025년 경기도에서 태어난 아이는 몇 명이에요? 그리고 2020년 부산광역시 인구밀도는?",
     ["2025년 경기도에서 태어난 아이는 몇 명이에요?", "2020년 부산광역시 인구밀도는?"], None),
    ("2024년 경기도 외국인주민 수와 출생아 수를 더하면 몇 명이야?", ["2024년 경기도 외국인주민 수", "2024년 경기도 출생아 수"], "sum"),
])
def test_rules_split_questions_on_different_measures(question, subs, op):
    split = split_by_rules(question, parse_query)
    assert (split.sub_questions, split.op, split.by) == (subs, op, "rule")


@pytest.mark.parametrize("question", [
    "2025년 2인 가구 수, 서울이랑 경기도 비교해줘",  # same measure, two regions: phase 1 compare
    "2024년 부산과 대구 중 조사망률이 더 높은 곳은 어디고 차이는 얼마야?",
    "2025년 1인 가구, 지역별로 다 더하면 몇 가구야?",  # the tail adds a sum but no conditions of its own
    "2023년 서울 일반가구 중 1인 가구 비중은?",
])
def test_rules_keep_one_table_questions_whole(question):
    split = split_by_rules(question, parse_query)
    assert split.sub_questions == [question] and not split.deferred


@pytest.mark.skipif(not CALC.is_file(), reason="calculation golden set not present")
def test_no_golden_single_question_is_split_or_deferred():
    """Single-turn parity guard: none of the 90 golden questions goes down the multi-query path."""
    for line in CALC.read_text(encoding="utf-8").splitlines():
        question = json.loads(line)["question"]
        split = split_by_rules(question, parse_query)
        assert split.sub_questions == [question] and not split.deferred, question


def test_a_connective_join_is_deferred_to_the_llm_and_verified():
    question = "2015년 서울 외국인주민은 몇 명이고 1인 가구는 몇 가구야?"
    assert split_by_rules(question, parse_query).deferred
    good = LLMSplit(sub_questions=["2015년 서울 외국인주민은 몇 명이야?", "2015년 서울 1인 가구는 몇 가구야?"])
    split = split_question(question, parse_query, lambda q: good)
    assert split.by == "llm" and split.sub_questions == good.sub_questions
    # a made-up year, region or word is thrown away: the turn stays whole
    for bad in (["2016년 서울 외국인주민은 몇 명이야?", "2015년 서울 1인 가구는 몇 가구야?"],
                ["2015년 부산 외국인주민은 몇 명이야?", "2015년 서울 1인 가구는 몇 가구야?"],
                ["2015년 서울 외국인 인구는 몇 명이야?", "2015년 서울 1인 가구는 몇 가구야?"]):
        assert not verify_split(LLMSplit(sub_questions=bad), question, parse_query)
        assert split_question(question, parse_query, lambda q, b=bad: LLMSplit(sub_questions=b)).sub_questions == [question]


def test_the_llm_may_add_question_endings_only():
    question = "2025년 전국 주민등록세대수와 인구밀도를 같이 알려줘"
    assert split_by_rules(question, parse_query).deferred
    ok = LLMSplit(sub_questions=["2025년 전국 주민등록세대수는 몇 개인가요?", "2025년 전국 인구밀도는 얼마인가요?"])
    assert verify_split(ok, question, parse_query)
    assert not verify_split(LLMSplit(sub_questions=["2025년 전국 주민등록세대수는 몇 개인가요?", "2025년 전국 인구수는?"]),
                            question, parse_query)


def test_an_llm_failure_keeps_the_turn_whole():
    def broken(question):
        raise RuntimeError("down")
    question = "2015년 서울 외국인주민은 몇 명이고 1인 가구는 몇 가구야?"
    assert split_question(question, parse_query, broken).sub_questions == [question]


def answer(value, unit="명", n=1) -> StatAnswer:
    facts = [Fact(id=f"f{i}", value=value + i, unit=unit, source_ref=f"T|I|11|202{i}") for i in range(n)]
    return StatAnswer(outcome="answered", text="x", result=StatResult(facts=facts),
                      parts=[FactPart(fact_id=f.id) for f in facts], source=source("101_T"))


def test_combine_computes_in_code_and_refuses_what_it_cannot_pick():
    assert combine("sum", [answer(100), answer(30)])["value"] == 130
    assert combine("diff", [answer(100), answer(30)])["value"] == 70
    assert combine("ratio", [answer(30), answer(120)]) | {"inputs": None} == {
        "op": "ratio", "value": 0.25, "unit": "배", "inputs": None, "reason": None}  # "몇 배"는 배수 (T3-61)
    assert combine("ratio", [answer(30), answer(120, unit="가구")])["reason"] == "unit_mismatch"
    assert combine("ratio", [answer(30), answer(0)])["reason"] == "zero_denominator"
    assert combine_text(combine("ratio", [answer(30), answer(120)])) == "두 값의 계산 결과(배수): 0.25배"
    assert combine_text(combine("ratio", [answer(240), answer(120)])) == "두 값의 계산 결과(배수): 2배"
    assert combine_text(combine("ratio", [answer(30), answer(120, unit="가구")])) == "두 값의 계산(배수)은 단위가 달라서 하지 않았어요."
    assert combine("sum", [answer(100), answer(30, unit="가구")])["reason"] == "unit_mismatch"
    assert combine("sum", [answer(100, n=2), answer(30)])["reason"] == "not_single_value"
    assert combine("sum", [answer(100), refused("101_T", "no_period").answer])["value"] is None


class KeyedSearch:
    """Phase 2 stand-in: the table depends on a word in the question."""

    def __init__(self, by_word: dict[str, str]):
        self.by_word, self.questions = by_word, []

    def stream(self, inp):
        self.questions.append(inp.question)
        key = next((k for w, k in self.by_word.items() if w in inp.question), None)
        picked = [table(key)] if key else []
        yield "output", SearchOutput(question=inp.question, route="found" if key else "refuse", picked=picked,
                                     candidates=picked, refusal_reason=None if key else "out_of_scope",
                                     refusal_text=None if key else "범위 밖이에요.")


def run(search, stat, question):
    return build_graph(search, STAT_LLM, summarize=stat).invoke({"messages": [("user", question)]})


def test_each_sub_question_gets_its_own_table_and_answer():
    search = KeyedSearch({"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"})
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    state = run(search, stat, "2024년 경기도 출생아 수와 외국인주민 수 알려줘")
    # T3-118: sub-questions run at once, so the fakes see the calls in any order; the answer keeps sub-question order
    assert sorted(search.questions) == sorted(["2024년 경기도 출생아 수", "2024년 경기도 외국인주민 수 알려줘"])
    assert sorted(k for _, k in stat.calls) == ["101_DT_BIRTH", "110_TX_FOREIGN"]
    assert [r["table_key"] for r in state["sub_results"]] == ["101_DT_BIRTH", "110_TX_FOREIGN"]
    result = chat_result(state)
    assert result.outcome == "answered" and result.answer_origin == "multi"
    assert result.answer == "\n\n".join(answered(k).answer.text for k in ("101_DT_BIRTH", "110_TX_FOREIGN"))
    assert state["active_table"] == "110_TX_FOREIGN"  # the next turn's "그 표" = the last answered part


def test_parts_on_the_same_table_go_back_to_one_question():
    search = KeyedSearch({"출생": "101_DT_VITAL", "사망": "101_DT_VITAL"})
    stat = Stat({"101_DT_VITAL": answered("101_DT_VITAL")})
    question = "2024년 출생아 수와 사망자 수 알려줘"
    state = run(search, stat, question)
    assert stat.calls == [(question, "101_DT_VITAL")]  # original wording, once
    assert chat_result(state).answer_origin == "stat" and state["outcome"] == "answered"


def test_one_refused_part_keeps_the_other_answer():
    search = KeyedSearch({"출생": "101_DT_BIRTH"})  # 외국인 → search refuses
    stat = Stat({"101_DT_BIRTH": answered("101_DT_BIRTH")})
    state = run(search, stat, "2024년 경기도 출생아 수와 외국인주민 수 알려줘")
    result = chat_result(state)
    assert result.outcome == "answered" and "범위 밖이에요." in result.answer
    assert [r["outcome"] for r in result.sub_results] == ["answered", "refused"]


def test_all_parts_refused_is_refused():
    search = KeyedSearch({"출생": "101_DT_BIRTH", "외국인": "110_TX_FOREIGN"})
    stat = Stat({"101_DT_BIRTH": refused("101_DT_BIRTH", "no_period"),
                 "110_TX_FOREIGN": refused("110_TX_FOREIGN", "no_period")})
    assert run(search, stat, "2024년 경기도 출생아 수와 외국인주민 수 알려줘")["outcome"] == "refused"


def test_a_sum_request_calls_combine_values():
    search = KeyedSearch({"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"})

    def out(key, value):
        fact = Fact(id="f1", value=value, unit="명", source_ref=f"{key}|I|11|2024")
        return StatOutput(answer=StatAnswer(outcome="answered", text=f"{value}명", result=StatResult(facts=[fact]),
                                            parts=[FactPart(fact_id="f1")], source=source(key)))

    stat = Stat({"110_TX_FOREIGN": out("110_TX_FOREIGN", 1000), "101_DT_BIRTH": out("101_DT_BIRTH", 234)})
    state = run(search, stat, "2024년 경기도 외국인주민 수와 출생아 수를 더하면 몇 명이야?")
    assert state["combined"]["value"] == 1234
    assert chat_result(state).answer.endswith("두 값의 계산 결과(합): 1,234명")


def test_each_answered_part_is_reviewed_for_its_source_line_and_numbers():
    """T3-103: multi answers go through the same code review as one-table answers (source line, unverified numbers)."""
    from kosis_agent.graph.step_tools import UNVERIFIED_TEXT

    bare = answered("101_DT_BIRTH").answer.model_copy(update={"text": "101_DT_BIRTH: 100명"})
    model = StatAnswer(outcome="answered", text=answered("110_TX_FOREIGN").answer.text, result=StatResult(),
                       parts=[{"kind": "text", "text": "100명"}], source=source("110_TX_FOREIGN"), numbers_origin="model")
    search = KeyedSearch({"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"})
    stat = Stat({"101_DT_BIRTH": StatOutput(answer=bare), "110_TX_FOREIGN": StatOutput(answer=model)})
    state = run(search, stat, "2024년 경기도 출생아 수와 외국인주민 수 알려줘")
    birth, foreign = state["sub_results"]
    assert birth["text"].endswith(f"출처: {source('101_DT_BIRTH').citation()}")
    assert UNVERIFIED_TEXT in foreign["text"] and UNVERIFIED_TEXT not in birth["text"]


# ---------------------------------------------------------------- T3-101: follow-ups of a multi-query turn
FIRST = "2024년 경기도 출생아 수와 외국인주민 수 알려줘"


class Reader:
    """LLM reader stand-in: the standalone sentence it returns for each follow-up, with use_previous_table."""

    def __init__(self, by_question: dict[str, tuple[str, bool]]):
        self.by_question, self.calls = by_question, []

    def __call__(self, previous, question):
        from kosis_agent.graph.context import LLMReading
        self.calls.append((previous, question))
        text, same = self.by_question[question]
        return LLMReading(standalone_question=text, use_previous_table=same)


def conversation(search, stat, reader):
    from kosis_agent.graph.state import new_checkpointer
    graph = build_graph(search, STAT_LLM, summarize=stat, checkpointer=new_checkpointer(), interpreter="llm", llm=reader)
    config = {"configurable": {"thread_id": "t3-101"}}
    return lambda q: graph.invoke({"messages": [("user", q)]}, config)


def keyed():
    search = KeyedSearch({"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"})
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    return search, stat


def test_multi_turn_hands_the_whole_question_to_the_next_turn():
    search, stat = keyed()
    reader = Reader({"2020년은?": ("2020년 경기도 출생아 수와 외국인주민 수 알려줘", True)})
    ask = conversation(search, stat, reader)
    state = ask(FIRST)
    assert (state["active_question"], state["active_multi"], state["active_table"]) == (FIRST, True, "110_TX_FOREIGN")
    ask("2020년은?")
    assert reader.calls == [(FIRST, "2020년은?")]  # the reader sees both measures, not only the last part


def test_follow_up_naming_no_measure_splits_again():
    search, stat = keyed()
    ask = conversation(search, stat, Reader({"2020년은?": ("2020년 경기도 출생아 수와 외국인주민 수 알려줘", True)}))
    ask(FIRST)
    stat.calls.clear()
    state = ask("2020년은?")
    assert sorted(k for _, k in stat.calls) == ["101_DT_BIRTH", "110_TX_FOREIGN"]  # each measure answered, not one reused table
    assert [r["table_key"] for r in state["sub_results"]] == ["101_DT_BIRTH", "110_TX_FOREIGN"]  # in sub-question order
    assert all(q.startswith("2020년") for q, _ in stat.calls)
    assert any(t["action"] == "multi_again" for t in state["trace"])
    assert state["active_multi"] is True


def test_one_measure_follow_up_does_not_reuse_the_last_part_table():
    search, stat = keyed()
    # the reader wrongly says "same table": the previous table is the 외국인 part, not 출생
    ask = conversation(search, stat, Reader({"출생아 수만 2020년으로": ("2020년 경기도 출생아 수 알려줘", True)}))
    ask(FIRST)
    stat.calls.clear()
    state = ask("출생아 수만 2020년으로")
    assert stat.calls == [("2020년 경기도 출생아 수 알려줘", "101_DT_BIRTH")]
    # T3-123: the 출생 part's own table is reused (not the last part's 외국인 table, not a new search)
    assert state["reused_table"] is True and state["active_multi"] is False


def test_reference_words_after_multi_keep_the_previous_table():
    search, stat = keyed()
    ask = conversation(search, stat, Reader({"그 표에서 2020년은?": ("2020년 경기도 외국인주민 수 알려줘", True)}))
    ask(FIRST)
    state = ask("그 표에서 2020년은?")
    assert state["reused_table"] is True and state["table_key"] == "110_TX_FOREIGN"


def test_same_table_parts_of_a_follow_up_ask_the_resolved_sentence():
    search = KeyedSearch({"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH", "사망": "101_DT_BIRTH"})
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    ask = conversation(search, stat, Reader({"출생아 수랑 사망자 수는?": ("2024년 경기도 출생아 수와 사망자 수 알려줘", False)}))
    ask(FIRST)
    stat.calls.clear()
    ask("출생아 수랑 사망자 수는?")
    assert stat.calls == [("2024년 경기도 출생아 수와 사망자 수 알려줘", "101_DT_BIRTH")]  # not the bare follow-up


def test_a_single_answer_is_not_a_multi_turn():
    search, stat = keyed()
    ask = conversation(search, stat, Reader({}))
    assert ask("2024년 경기도 출생아 수 알려줘")["active_multi"] is False
