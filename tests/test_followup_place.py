"""T3-110 R3·R4: "거기" = 직전 답의 시도, 직전 대화 없는 가리키는 말은 되묻기 (QA55 M2-3, D06)."""

from kosis_agent.graph.followup import answer_place, dangling_reference, fill_place
from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.state import new_checkpointer
from kosis_rag.parse.node import parse_query as parse
from tests.test_workflow import STAT_LLM, Search, Stat, answered

GG = {"id": "f1", "dims": {"행정구역별": "경기도"}}
SEOUL = {"id": "f2", "dims": {"행정구역별": "서울특별시"}}
NATION = {"id": "f3", "dims": {"행정구역별": "전국"}}


def test_answer_place_reads_the_key_fact_or_a_single_place():
    assert answer_place([GG, SEOUL], "f1") == "경기도"  # 핵심 값의 시도
    assert answer_place([GG, {"id": "f9", "dims": {"행정구역별": "경기도"}}], None) == "경기도"  # 모두 같은 시도
    assert answer_place([GG, SEOUL], None) is None  # 둘 이상
    assert answer_place([NATION], "f3") is None and answer_place([], None) is None


def test_fill_place_replaces_the_pointing_word_only():
    assert fill_place("거기 이혼 건수는?", "경기도", parse) == "경기도 이혼 건수는?"
    assert fill_place("거기서 사망자 수는?", "경기도", parse) == "경기도 사망자 수는?"
    assert fill_place("부산 이혼 건수는?", "경기도", parse) is None  # 이미 시도를 말함
    assert fill_place("이혼 건수는?", "경기도", parse) is None  # 가리키는 말 없음
    assert fill_place("거기 이혼 건수는?", None, parse) is None


def test_dangling_reference():
    assert dangling_reference("작년 거랑 비교해줘", parse)
    assert dangling_reference("그거 얼마야?", parse)
    assert not dangling_reference("2023년 출생아 수 비교해줘", parse)  # 지표가 있음
    assert not dangling_reference("거제시 인구", parse)  # 낱말의 일부


def test_first_turn_pointing_back_is_asked_back_without_search():
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    graph = build_graph(search, STAT_LLM, summarize=stat, checkpointer=new_checkpointer(), parse=parse)
    out = graph.invoke({"messages": [("user", "작년 거랑 비교해줘")]}, {"configurable": {"thread_id": "t"}})
    assert out["outcome"] == "clarify" and search.questions == [] and stat.calls == []
