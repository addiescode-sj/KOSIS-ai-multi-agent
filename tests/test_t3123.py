"""T3-123: a follow-up of a multi-query turn reuses the table of the sub-question it continues (no search)."""

from kosis_agent.graph.followup import sub_table
from kosis_rag.parse.node import parse_query

from tests.test_multiquery import FIRST, KeyedSearch, Reader, conversation, keyed
from tests.test_workflow import Stat, answered, refused

SUBS = [{"question": "2024년 경기도 출생아 수", "table_key": "101_DT_BIRTH"},
        {"question": "2024년 경기도 외국인주민 수 알려줘", "table_key": "110_TX_FOREIGN"}]


def pick(question, subs=SUBS, regions_of=None):
    return sub_table(question, subs, parse_query, regions_of)


def test_sub_table_picks_the_one_sub_question_holding_the_measures():
    assert pick("2020년 경기도 출생아 수 알려줘") == "101_DT_BIRTH"
    assert pick("2020년 경기도 외국인주민 수는?") == "110_TX_FOREIGN"


def test_sub_table_picks_nothing_when_unsure():
    assert pick("2020년은?") is None  # no measure the parser knows
    assert pick("2020년 경기도 출생아 수와 외국인주민 수") is None  # two parts' measures in one sentence
    assert pick("2020년 경기도 사망자 수") is None  # a measure no part asked
    twice = [*SUBS, {"question": "2023년 서울 출생아 수", "table_key": "101_DT_BIRTH2"}]
    assert pick("2020년 경기도 출생아 수", twice) is None  # two parts match


def test_sub_table_checks_the_table_has_the_asked_region():
    only_gyeonggi = lambda key: {"경기도"}  # noqa: E731
    assert pick("2020년 경기도 출생아 수", regions_of=only_gyeonggi) == "101_DT_BIRTH"
    assert pick("2020년 부산 출생아 수", regions_of=only_gyeonggi) is None


def test_a_multi_turn_keeps_the_answered_parts_for_the_next_turn():
    search, stat = keyed()
    state = conversation(search, stat, Reader({}))(FIRST)
    assert [s["table_key"] for s in state["active_subs"]] == ["101_DT_BIRTH", "110_TX_FOREIGN"]


def test_both_measures_follow_up_answers_each_part_on_its_table_without_searching():
    search, stat = keyed()
    ask = conversation(search, stat, Reader({"2020년은?": ("2020년 경기도 출생아 수와 외국인주민 수 알려줘", True)}))
    ask(FIRST)
    search.questions.clear()
    stat.calls.clear()
    state = ask("2020년은?")
    assert not any(q.startswith("2020년 경기도") for q in search.questions)  # the parts are not searched again
    assert [r["table_key"] for r in state["sub_results"]] == ["101_DT_BIRTH", "110_TX_FOREIGN"]
    assert all(q.startswith("2020년") for q, _ in stat.calls)
    assert any(t["action"] == "reuse_subs" for t in state["trace"])
    assert [s["table_key"] for s in state["active_subs"]] == ["101_DT_BIRTH", "110_TX_FOREIGN"]  # a third turn can go on


def test_one_measure_follow_up_reuses_that_part_table_without_searching():
    search, stat = keyed()
    ask = conversation(search, stat, Reader({"외국인주민 수는 2020년에 얼마였어?": ("2020년 경기도 외국인주민 수는 얼마였어?", False)}))
    ask(FIRST)
    search.questions.clear()
    stat.calls.clear()
    state = ask("외국인주민 수는 2020년에 얼마였어?")
    assert stat.calls == [("2020년 경기도 외국인주민 수는 얼마였어?", "110_TX_FOREIGN")]
    assert "2020년 경기도 외국인주민 수는 얼마였어?" not in search.questions
    assert state["reused_table"] is True and state["active_subs"] is None  # a one-table answer is not a multi turn


def test_a_reused_part_table_that_lacks_the_period_falls_back_to_a_search():
    search = KeyedSearch({"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"})
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    ask = conversation(search, stat, Reader({"출생아 수만 2010년으로": ("2010년 경기도 출생아 수 알려줘", False)}))
    ask(FIRST)
    stat.by_key["101_DT_BIRTH"] = refused("101_DT_BIRTH", "no_period")
    search.questions.clear()
    ask("출생아 수만 2010년으로")
    assert "2010년 경기도 출생아 수 알려줘" in search.questions  # carried-over rule: search with the resolved sentence


# ---------------------------------------------------------------- a multi-table answer (one phase 1 call, several tables)
def two_table_answer():
    from kosis_ai.schemas import Fact, FactPart, StatAnswer, StatResult
    from kosis_chat.schemas.io import StatOutput

    from tests.test_workflow import source

    facts = [Fact(id="f1", value=100, unit="명", source_ref="DT_BIRTH|T1|41|2024", dims={"시도": "경기도", "항목": "출생아수"}),
             Fact(id="f2", value=200, unit="명", source_ref="TX_FOREIGN|T1|41|2024",
                  dims={"시도": "경기도", "항목": "시도별 외국인주민 현황"})]
    return StatOutput(answer=StatAnswer(outcome="answered", text="100명, 200명", result=StatResult(facts=facts),
                                        parts=[FactPart(fact_id="f1"), FactPart(fact_id="f2")],
                                        source=source("101_DT_BIRTH")))


def test_table_subs_names_each_table_by_the_facts_read_from_it():
    from kosis_agent.graph.main_graph import table_subs

    subs = table_subs(two_table_answer(), ["101_DT_BIRTH", "110_TX_FOREIGN"])
    assert [s["table_key"] for s in subs] == ["101_DT_BIRTH", "110_TX_FOREIGN"]
    assert pick("2020년 경기도 출생아 수", subs) == "101_DT_BIRTH"
    assert pick("2020년 경기도 외국인주민 수", subs) == "110_TX_FOREIGN"
    assert table_subs(two_table_answer(), ["101_DT_BIRTH", "101_DT_OTHER"]) is None  # facts from one listed table only


def test_table_subs_drops_brackets_so_the_parser_reads_one_person_households():
    from kosis_agent.graph.main_graph import table_subs
    from kosis_ai.schemas import Fact

    out = two_table_answer()
    out.answer.result.facts[0] = Fact(id="f1", value=1, unit="가구", source_ref="DT_BIRTH|T1|41|2024",
                                      dims={"항목": "1인 (가구)"})
    subs = table_subs(out, ["101_DT_BIRTH", "110_TX_FOREIGN"])
    assert pick("2020년 경기도 1인 가구 수", subs) == "101_DT_BIRTH"


def test_a_follow_up_of_a_multi_table_answer_asks_each_table_on_its_own():
    from kosis_agent.graph.main_graph import build_graph
    from kosis_agent.graph.state import new_checkpointer

    from tests.test_together import Many, together_search
    from tests.test_workflow import STAT_LLM

    keys = ["101_DT_BIRTH", "110_TX_FOREIGN"]
    search = together_search(keys, keys)
    stat, many = Stat({k: answered(k) for k in keys}), Many({tuple(keys): two_table_answer()})
    reader = Reader({"2020년은?": ("2020년 경기도 출생아 수와 외국인주민 수 알려줘", True)})
    # split=False keeps the rule plan from decomposing the first turn, so it is one phase 1 call with both tables
    graph = build_graph(search, STAT_LLM, summarize=stat, summarize_many=many, checkpointer=new_checkpointer(),
                        interpreter="llm", llm=reader, split=False)
    config = {"configurable": {"thread_id": "t3-123"}}
    first = graph.invoke({"messages": [("user", FIRST)]}, config)
    assert first["active_multi"] is True and [s["table_key"] for s in first["active_subs"]] == keys
    state = graph.invoke({"messages": [("user", "2020년은?")]}, config)
    assert sorted(k for _, k in stat.calls) == keys  # each table on its own, not the first table for both measures
    assert [r["table_key"] for r in state["sub_results"]] == keys
