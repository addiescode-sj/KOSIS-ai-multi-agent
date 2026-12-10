"""T3-110 R3·R4: "거기" = 직전 답의 시도, 직전 대화 없는 가리키는 말은 되묻기 (QA55 M2-3, D06)."""

from kosis_agent.graph.followup import answer_place, dangling_reference, fill_place, place_follow, unclear_place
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
    diff = {"id": "d1", "dims": None, "derivation": "f1 - f9"}  # T3-132: 핵심 값이 차이면 인용한 값들의 시도
    assert answer_place([GG, diff], "d1", ["f1", "d1"]) == "경기도"
    assert answer_place([GG, SEOUL, diff], "d1", ["f1", "f2", "d1"]) is None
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
    # PR #120 리뷰: 시점 낱말은 지시어가 아니고, 사전에 없는 지표가 남으면 27B 검색 판단을 따른다
    assert not dangling_reference("방금 발표된 고용률 알려줘", parse)
    assert not dangling_reference("그때 실업률은?", parse)
    assert not dangling_reference("그거 고용률이랑 비교해줘", parse)


def test_place_follow_reuses_the_table_only_for_the_same_measure():
    prev = "2023년 시도별 혼인 건수 중 가장 많은 곳은?"
    assert place_follow("경기도 이혼 건수는?", prev, parse) == ("2023년 경기도 이혼 건수는?", True)
    assert place_follow("경기도 고용률은?", prev, parse)[1]  # 사전에 없는 지표도 바뀐 것으로 본다
    assert not place_follow("경기도 혼인 건수는?", prev, parse)[1]
    assert not place_follow("경기도는?", prev, parse)[1]  # 남는 말이 없으면 같은 지표


def test_first_turn_pointing_back_is_asked_back_without_search():
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    graph = build_graph(search, STAT_LLM, summarize=stat, checkpointer=new_checkpointer(), parse=parse)
    out = graph.invoke({"messages": [("user", "작년 거랑 비교해줘")]}, {"configurable": {"thread_id": "t"}})
    assert out["outcome"] == "clarify" and search.questions == [] and stat.calls == []


def test_unclear_place():
    assert unclear_place("거기 사망자 수는?", None, parse)  # 직전 답이 시도 하나를 가리키지 않음
    assert not unclear_place("거기 사망자 수는?", "경기도", parse)
    assert not unclear_place("부산 사망자 수는?", None, parse)  # 시도를 말함
    assert not unclear_place("사망자 수는?", None, parse)  # 가리키는 말 없음


def test_unclear_place_is_asked_back_not_answered_from_the_previous_table():
    """T3-110 측정 P11: 17개 시도 나열 뒤 "거기 사망자 수는?"이 직전 출생 표의 값을 사망자 수로 답했다."""
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    graph = build_graph(search, STAT_LLM, summarize=stat, checkpointer=new_checkpointer(), parse=parse)
    config = {"configurable": {"thread_id": "t"}}
    graph.invoke({"messages": [("user", "2023년 시도별 출생아 수")]}, config)  # 답의 값에 시도 하나가 없음
    out = graph.invoke({"messages": [("user", "거기 사망자 수는?")]}, config)
    assert out["outcome"] == "clarify" and len(stat.calls) == 1
    assert "지역" in out["messages"][-1].content
