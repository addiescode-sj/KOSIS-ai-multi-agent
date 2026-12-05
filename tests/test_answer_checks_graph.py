"""T3-109 리뷰 should-fix 11: 답 직후 검사(region_check·calc_kinds)가 그래프 흐름에서 어떻게 끝나는가.

오프라인 테스트다. 실전 2는 test_workflow의 가짜 검색, 실전 1은 표 키별 가짜 답(지어낸 라벨·값)이다.
확인하는 것:
- a) 지역 어긋남 거절은 finalize에서 refused로 끝나고, 툴 결과 spans에 answer_check가 남는다
- b) 이월 턴의 지역 거절(class_mismatch)은 지금처럼 다시 쓴 문장으로 다시 검색한다(검사가 경로를 바꾸지 않음)
- c) S2 계산 거절은 이월 턴에서도 다시 검색·다른 표 재시도를 하지 않고, 다중 표(together) 경로에서도 표 하나로
     다시 묻지 않는다
- d) 스위치를 끄면 지금과 같다(answer_check 없음, 답 그대로)
"""

from __future__ import annotations

import json

from kosis_agent.graph.answer_checks import CALC_REFUSAL, CALC_TEXT, REGION_REFUSAL
from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.state import chat_result, new_checkpointer
from kosis_ai.schemas import Fact, FactPart, StatAnswer, StatResult
from kosis_chat.schemas.io import StatOutput
from kosis_rag.shared.vocab import SIDO_ORDER
from tests.test_together import Many, together_search
from tests.test_workflow import PREV, STAT_LLM, KeyedSearch, Search, Stat, refused, source

ALL_SIDO = set(SIDO_ORDER)
ON = {"region_check": True, "calc_kinds": ("count", "streak"), "regions_of": lambda key: ALL_SIDO}
OFF = {"regions_of": lambda key: ALL_SIDO}


def read(key: str, dims: dict[str, str], value: float, unit: str | None, text: str) -> StatOutput:
    """표 key의 칸 하나(dims)를 읽은 가상 답. spans에 실전 1 단계 하나를 둔다."""
    fact = Fact(id="f1", value=value, unit=unit, period="2024", dims=dims,
                source_ref=f"{key.partition('_')[2]}|T1|11|2024")
    answer = StatAnswer(outcome="answered", text=f"{text}\n\n출처: {source(key).citation()}",
                        result=StatResult(facts=[fact]), parts=[FactPart(fact_id="f1")], source=source(key))
    return StatOutput(answer=answer, spans=[{"name": "compose", "status": "ok"}])


def births(key: str, region: str) -> StatOutput:
    return read(key, {"행정구역별(시도)": region, "항목": "출생아 수"}, 13250.0, "명", f"{region} 출생아 수는 13,250명입니다.")


def city_count(key: str) -> StatOutput:
    """행정구역수 표: 시수(단위 개) = 개수 지표 칸."""
    return read(key, {"행정구역별": "전국", "항목": "시수"}, 75.0, "개", "시는 75개입니다.")


def population(key: str) -> StatOutput:
    """총인구 칸(단위 명): 개수 지표가 아니다."""
    return read(key, {"행정구역별": "전국", "항목": "총인구수"}, 51200000.0, "명", "총인구는 51,200,000명입니다.")


def checks(stat: StatOutput | None) -> list[dict]:
    return [json.loads(s["attributes"]["answer_check"]) for s in (stat.spans if stat else [])
            if s.get("name") == "answer_check"]


def run(search, stat, question, **kw):
    return build_graph(search, STAT_LLM, summarize=stat, **kw).invoke({"messages": [("user", question)]})


def conversation(search, stat, **kw):
    graph = build_graph(search, STAT_LLM, summarize=stat, checkpointer=new_checkpointer(), **kw)
    config = {"configurable": {"thread_id": "t"}}
    return lambda question: graph.invoke({"messages": [("user", question)]}, config)


# ---------------------------------------------------------------- a) 지역 어긋남 거절로 턴이 끝남


def test_a_region_swap_ends_the_turn_refused_with_the_check_recorded():
    stat = Stat({"101_A": births("101_A", "부산광역시"), "101_B": births("101_B", "대구광역시")})
    out = run(Search(["101_A", "101_B"]), stat, "2024년 대구 출생아 수", **ON)
    r = chat_result(out)
    assert [k for _, k in stat.calls] == ["101_A"]  # 기본 예산 0: 다른 표로 다시 묻지 않음
    assert r.outcome == "refused" and r.no_answer_reason == "class_mismatch" and r.table_key == "101_A"
    assert r.answer == REGION_REFUSAL.format(asked="대구광역시")
    assert "13,250" not in r.answer and "부산광역시" not in r.answer
    assert out["stat"].chart is None
    assert checks(out["stat"]) == [{"kind": "region_swap", "asked": ["대구광역시"], "read": ["부산광역시"]}]


def test_a_matching_region_passes_with_switches_on():
    stat = Stat({"101_A": births("101_A", "대구광역시")})
    out = run(Search(["101_A"]), stat, "2024년 대구 출생아 수", **ON)
    r = chat_result(out)
    assert r.outcome == "answered" and r.answer.startswith("대구광역시 출생아 수는 13,250명입니다.")
    assert checks(out["stat"]) == []


# ---------------------------------------------------------------- b) 이월 턴의 지역 거절은 지금처럼 다시 검색


def test_a_region_refusal_on_a_carried_over_turn_searches_again():
    """'부산은?' → 직전 표(101_GG)가 경기도 칸으로 답함 → 검사가 class_mismatch로 바꿈 → 다시 쓴 문장으로 검색 → 101_BS."""
    search = KeyedSearch({"경기도": ["101_GG"], "부산광역시": ["101_BS"]})
    stat = Stat({"101_GG": births("101_GG", "경기도"), "101_BS": births("101_BS", "부산광역시")})
    ask = conversation(search, stat, **ON)
    assert chat_result(ask(PREV)).outcome == "answered"
    out = ask("부산은?")
    r = chat_result(out)
    assert search.questions[-1] == "2025년 부산광역시에서 태어난 아이는 몇 명이에요?"
    assert [k for _, k in stat.calls[-2:]] == ["101_GG", "101_BS"]
    assert r.outcome == "answered" and r.table_key == "101_BS" and r.attempted_keys == ["101_GG", "101_BS"]
    assert r.answer.startswith("부산광역시 출생아 수는")


def test_without_the_region_check_the_carried_over_turn_answers_from_the_wrong_row():
    """d) 스위치 끔: 같은 대화에서 직전 표의 경기도 칸 답이 그대로 나간다(지금 동작)."""
    search = KeyedSearch({"경기도": ["101_GG"], "부산광역시": ["101_BS"]})
    stat = Stat({"101_GG": births("101_GG", "경기도"), "101_BS": births("101_BS", "부산광역시")})
    ask = conversation(search, stat, **OFF)
    ask(PREV)
    out = ask("부산은?")
    r = chat_result(out)
    assert len(search.questions) == 1 and r.outcome == "answered" and r.table_key == "101_GG"
    assert r.answer.startswith("경기도 출생아 수는") and checks(out["stat"]) == []


# ---------------------------------------------------------------- c) S2 계산 거절은 다시 찾거나 다시 묻지 않음

CITY_Q = "2024년 인구 50만 이상인 시는 몇 개야?"


def test_a_count_question_answered_from_a_count_cell_passes():
    stat = Stat({"101_A": city_count("101_A")})
    out = run(Search(["101_A"]), stat, CITY_Q, **ON)
    assert chat_result(out).outcome == "answered" and checks(out["stat"]) == []


def test_a_calc_refusal_on_a_carried_over_turn_does_not_search_again():
    search = Search(["101_A"])
    stat = Stat({"101_A": city_count("101_A")})
    ask = conversation(search, stat, **ON)
    assert chat_result(ask(CITY_Q)).outcome == "answered"
    stat.by_key["101_A"] = population("101_A")  # 이번에는 실전 1이 총인구 칸으로 답함
    out = ask("2020년은?")
    r = chat_result(out)
    assert stat.calls[-1] == ("2020년 인구 50만 이상인 시는 몇 개야?", "101_A")
    assert len(search.questions) == 1 and len(stat.calls) == 2  # 다시 검색·재시도 없음
    assert r.outcome == "refused" and r.no_answer_reason == "out_of_scope" and r.attempted_keys == ["101_A"]
    assert r.answer == CALC_REFUSAL.format(what=CALC_TEXT["count"])
    assert checks(out["stat"]) == [{"kind": "calc_count"}]


def test_a_phase1_out_of_scope_refusal_on_a_carried_over_turn_still_searches_again():
    """대조: 실전 1 자신의 out_of_scope 거절(S2 문장이 아님)은 지금처럼 이월 턴에서 다시 검색한다."""
    search = Search(["101_A"])
    stat = Stat({"101_A": city_count("101_A")})
    ask = conversation(search, stat, **ON)
    ask(CITY_Q)
    stat.by_key["101_A"] = refused("101_A", "out_of_scope")
    r = chat_result(ask("2020년은?"))
    assert len(search.questions) == 2 and r.outcome == "refused" and r.no_answer_reason == "out_of_scope"


def test_a_calc_refusal_is_not_retried_on_another_table():
    stat = Stat({"101_A": population("101_A"), "101_B": city_count("101_B")})
    r = chat_result(run(Search(["101_A", "101_B"]), stat, CITY_Q, alt_table_budget=1, **ON))
    assert [k for _, k in stat.calls] == ["101_A"]
    assert r.outcome == "refused" and r.no_answer_reason == "out_of_scope" and r.attempted_keys == ["101_A"]


def test_a_calc_refusal_of_a_together_answer_is_not_asked_again_with_one_table():
    stat = Stat({})  # 표 하나로 다시 물으면 KeyError
    many = Many({("101_A", "101_B"): population("101_A")})
    out = run(together_search(["101_A", "101_B"], ["101_A", "101_B"]), stat, CITY_Q, summarize_many=many, **ON)
    r = chat_result(out)
    assert len(many.calls) == 1 and stat.calls == []
    assert r.outcome == "refused" and r.no_answer_reason == "out_of_scope" and r.attempted_keys == ["101_A+101_B"]
    assert checks(out["stat"]) == [{"kind": "calc_count"}]


# ---------------------------------------------------------------- d) 스위치 끔 = 지금 동작


def test_switches_off_keep_the_region_swap_answer():
    answer = births("101_A", "부산광역시")
    stat = Stat({"101_A": answer})
    out = run(Search(["101_A"]), stat, "2024년 대구 출생아 수", **OFF)
    r = chat_result(out)
    assert r.outcome == "answered" and r.stat_answer == answer.answer and out["stat"] == answer
    assert checks(out["stat"]) == []


def test_switches_off_keep_the_count_answer_and_the_together_path():
    stat = Stat({})
    many = Many({("101_A", "101_B"): population("101_A")})
    out = run(together_search(["101_A", "101_B"], ["101_A", "101_B"]), stat, CITY_Q, summarize_many=many, **OFF)
    r = chat_result(out)
    assert r.outcome == "answered" and r.attempted_keys == ["101_A+101_B"] and checks(out["stat"]) == []
