"""T3-109 S1·S2: 실전 1 답 직후 코드 검사(kosis_agent.graph.answer_checks)와 summarize_stat 툴 안의 연결.

오프라인 테스트다. 아래 표·라벨·값은 모두 지어낸 가상 데이터다.
"""

from __future__ import annotations

import json

import pytest

from kosis_agent.graph.answer_checks import (
    CALC_REFUSAL,
    CALC_TEXT,
    WHOLE,
    CalcGap,
    RegionCheck,
    apply_checks,
    available_text,
    calc_done,
    calc_gap,
    calc_refused,
    check_refused,
    count_cell,
    detect_kinds,
    parse_calc_check,
    refused,
    region_conflict,
)
from kosis_agent.services.statistics import NOT_IN_CATALOG_TEXT, make_summarize_stat_tool
from kosis_ai.schemas import (
    ChartPoint,
    ChartSeries,
    ChartSpec,
    Fact,
    FactPart,
    Refusal,
    Source,
    StatAnswer,
    StatResult,
)
from kosis_chat.schemas.io import StatOutput
from kosis_chat.schemas.resources import LLMConfig as StatLLMConfig
from kosis_rag.shared.vocab import SIDO_ORDER

STAT_LLM = StatLLMConfig(model="mock", provider="mock")
SRC = Source(org_id="101", tbl_id="DT_FAKE1", survey_nm="가상 인구조사", tbl_nm="가상 시도별 출생아 수")
ALL_SIDO = set(SIDO_ORDER)
SIDO_KEY = "행정구역별(시도)"
SIGUNGU = {
    "중구": ["서울특별시", "부산광역시", "대구광역시", "인천광역시"],  # 여러 시도에 있는 이름
    "수성구": ["대구광역시"],
    "해운대구": ["부산광역시"],
}


def cell(fid: str, dims: dict[str, str], value: float = 48213.0, period: str = "2024", unit: str | None = "명") -> Fact:
    return Fact(id=fid, value=value, unit=unit, period=period, dims=dims, source_ref=f"DT_FAKE1|T1|{fid[1:]}|{period}")


def place(fid: str, label: str, value: float = 48213.0) -> Fact:
    return cell(fid, {SIDO_KEY: label, "항목": "출생아 수"}, value)


def answered(*facts: Fact, extra: tuple[Fact, ...] = (), default_applied: dict[str, str] | None = None) -> StatAnswer:
    """facts를 모두 인용한 답함 StatAnswer. extra는 result에만 있고 인용하지 않은 사실."""
    return StatAnswer(outcome="answered", text="가상 답: 48,213명\n\n출처: " + SRC.citation(),
                      result=StatResult(facts=[*facts, *extra]), parts=[FactPart(fact_id=f.id) for f in facts],
                      source=SRC, numbers_origin="code", default_applied=default_applied or {})


def refused_answer(reason: str = "no_period", message: str = "없음") -> StatAnswer:
    return StatAnswer(outcome="refused", text=message, refusal=Refusal(reason=reason, message=message), source=SRC)


# ---------------------------------------------------------------- S1 region_conflict


def test_swap_asked_one_metro_city_read_another():
    check = region_conflict("대구 2024년 출생아 수는?", ["대구광역시"], answered(place("f1", "부산광역시")),
                            table_regions=ALL_SIDO)
    assert check == RegionCheck("region_swap", ["대구광역시"], ["부산광역시"])
    assert check.record() == {"kind": "region_swap", "asked": ["대구광역시"], "read": ["부산광역시"]}


@pytest.mark.parametrize("whole", ["전국", "계", "합계", "전체"])
def test_whole_only_read_is_region_whole(whole):
    check = region_conflict("대구 2024년 출생아 수는?", ["대구광역시"], answered(place("f1", whole)),
                            table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_whole"
    assert check.asked == ["대구광역시"] and check.read == [WHOLE]


def test_compare_with_both_asked_read_passes():
    answer = answered(place("f1", "대구광역시"), place("f2", "부산광역시", 30000.0))
    assert region_conflict("대구와 부산 출생아 수 비교", ["대구광역시", "부산광역시"], answer,
                           table_regions=ALL_SIDO) is None


def test_compare_with_one_asked_read_passes():
    answer = answered(place("f1", "대구광역시"))
    assert region_conflict("대구와 부산 출생아 수 비교", ["대구광역시", "부산광역시"], answer,
                           table_regions=ALL_SIDO) is None


def test_ranking_over_all_sido_including_asked_passes():
    facts = [place(f"f{n}", name, 1000.0 + n) for n, name in enumerate(SIDO_ORDER, 1)]
    assert len(facts) == 17
    assert region_conflict("대구는 17개 시도 중 몇 위야?", ["대구광역시"], answered(*facts),
                           table_regions=ALL_SIDO) is None


def test_ranking_without_the_asked_sido_is_a_swap():
    others = [name for name in SIDO_ORDER if name != "대구광역시"]
    facts = [place(f"f{n}", name, 1000.0 + n) for n, name in enumerate(others, 1)]
    check = region_conflict("대구는 17개 시도 중 몇 위야?", ["대구광역시"], answered(*facts), table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_swap" and check.read == others


CAPITAL = ["서울특별시", "인천광역시", "경기도"]


def test_wide_word_read_as_a_row_passes():
    answer = answered(cell("f1", {"권역별": "수도권", "항목": "출생아 수"}))
    assert region_conflict("수도권 출생아 수는?", CAPITAL, answer, table_regions=ALL_SIDO) is None
    # 묶음 말의 시도 하나를 물어도 수도권 행이 덮는다
    assert region_conflict("경기도 출생아 수는?", ["경기도"], answer, table_regions=ALL_SIDO) is None


def test_wide_word_with_only_whole_read_is_region_whole():
    answer = answered(cell("f1", {"권역별": "전국", "항목": "출생아 수"}))
    check = region_conflict("수도권 출생아 수는?", CAPITAL, answer, table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_whole" and check.asked == CAPITAL


@pytest.mark.parametrize("question, asked", [
    ("서울을 제외한 지역의 출생아 수는?", ["서울특별시"]),
    ("수도권 외 지역 출생아 수는?", CAPITAL),
    ("부산 빼고 출생아가 가장 많은 곳은?", ["부산광역시"]),
])
def test_exclusion_word_after_region_is_not_judged(question, asked):
    assert region_conflict(question, asked, answered(place("f1", "전국")), table_regions=ALL_SIDO) is None


@pytest.mark.parametrize("question", [
    "서울 다음으로 인구 많은 시도는?",
    "서울보다 인구가 많은 시도는?",
    "서울이 아닌 시도의 1인 가구 수는?",
])
def test_reference_word_after_region_is_not_judged(question):
    """다음으로·보다·아닌: 서울은 기준일 뿐 답 대상이 아니다. 다른 시도(경기도)를 읽어도 거절하지 않는다."""
    answer = answered(place("f1", "경기도"))
    assert region_conflict(question, ["서울특별시"], answer, table_regions=ALL_SIDO) is None
    assert region_conflict(question, ["서울특별시"], answered(place("f1", "전국")), table_regions=ALL_SIDO) is None


def test_the_same_region_without_a_reference_word_is_judged():
    check = region_conflict("서울 인구는 몇 명이야?", ["서울특별시"], answered(place("f1", "경기도")),
                            table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_swap"


def test_word_starting_with_oe_is_not_an_exclusion():
    # "외국인"은 낱말이지 제외 말 "외"가 아니다
    check = region_conflict("서울 외국인 수는?", ["서울특별시"], answered(place("f1", "부산광역시")),
                            table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_swap"


@pytest.mark.parametrize("question", ["경기 침체 때 혼인 건수는?", "경기가 안 좋던 해의 출생아 수는?"])
def test_economic_gyeonggi_is_not_the_province(question):
    assert region_conflict(question, ["경기도"], answered(place("f1", "전국")), table_regions=ALL_SIDO) is None


def test_economic_gyeonggi_with_the_province_named_is_judged():
    check = region_conflict("경기도 경기 침체 시기 혼인 건수는?", ["경기도"], answered(place("f1", "전국")),
                            table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_whole" and check.asked == ["경기도"]


def test_sigungu_label_of_the_asked_sido_passes():
    answer = answered(cell("f1", {"시군구별": "수성구"}))
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], answer, sigungu=SIGUNGU, table_regions=ALL_SIDO) is None


def test_sigungu_label_of_another_sido_is_a_swap():
    answer = answered(cell("f1", {"시군구별": "해운대구"}))
    check = region_conflict("대구 출생아 수는?", ["대구광역시"], answer, sigungu=SIGUNGU, table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_swap" and check.read == ["부산광역시"]


def test_shared_sigungu_name_maps_to_every_sido_it_is_in():
    answer = answered(cell("f1", {"시군구별": "중구"}))
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], answer, sigungu=SIGUNGU, table_regions=ALL_SIDO) is None
    check = region_conflict("광주 출생아 수는?", ["광주광역시"], answer, sigungu=SIGUNGU, table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_swap"
    assert check.read == ["서울특별시", "부산광역시", "대구광역시", "인천광역시"]


def test_sido_then_sigungu_label_reads_its_first_word():
    answer = answered(cell("f1", {"시군구별": "서울특별시 중구"}))
    check = region_conflict("대구 출생아 수는?", ["대구광역시"], answer, table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_swap" and check.read == ["서울특별시"]


@pytest.mark.parametrize("label, asked", [("강원도", "강원특별자치도"), ("전라북도", "전북특별자치도"),
                                          ("대구직할시", "대구광역시")])
def test_old_name_label_counts_as_the_asked_sido(label, asked):
    assert region_conflict("출생아 수는?", [asked], answered(place("f1", label)), table_regions=ALL_SIDO) is None


def test_old_name_label_of_another_sido_is_a_swap():
    check = region_conflict("대구 출생아 수는?", ["대구광역시"], answered(place("f1", "부산직할시")),
                            table_regions=ALL_SIDO)
    assert check is not None and check.read == ["부산광역시"]


def test_unknown_labels_are_not_judged():
    answer = answered(cell("f1", {"행정구역별": "새빛시"}), cell("f2", {"행정구역별": "한울군"}))
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], answer, table_regions=ALL_SIDO) is None
    # 사전 없이 읽은 시군구 이름도 알아보지 못한 라벨이다
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], answered(cell("f1", {"시군구별": "수성구"})),
                           table_regions=ALL_SIDO) is None


def test_whole_next_to_an_unknown_label_is_not_region_whole():
    """'전국'과 알아보지 못한 '신북읍'을 함께 읽음: 신북읍이 질문 지역 안일 수 있어 판단하지 않는다."""
    answer = answered(cell("f1", {"행정구역별": "전국", "항목": "1인 가구"}, unit="가구"),
                      cell("f2", {"행정구역별": "신북읍", "항목": "1인 가구"}, 812.0, unit="가구"))
    assert region_conflict("강원 1인 가구 수는?", ["강원특별자치도"], answer, table_regions=ALL_SIDO) is None
    # 같은 질문에 '전국'만 읽었으면 region_whole (위 판단이 unknown 때문임을 확인)
    only_whole = answered(cell("f1", {"행정구역별": "전국", "항목": "1인 가구"}, unit="가구"))
    check = region_conflict("강원 1인 가구 수는?", ["강원특별자치도"], only_whole, table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_whole"


def test_single_sido_table_whole_row_is_not_region_whole():
    """경상남도 전용 표의 '계'는 경상남도 합계다: 표 시도가 하나면 전체 판정을 하지 않는다."""
    answer = answered(cell("f1", {"행정구역별": "계", "항목": "혼인 건수"}, 10512.0, unit="건"))
    assert region_conflict("2024년 경상남도 혼인 건수는?", ["경상남도"], answer, table_regions={"경상남도"}) is None
    # 같은 답이라도 표가 여러 시도를 가지면 region_whole
    check = region_conflict("2024년 경상남도 혼인 건수는?", ["경상남도"], answer, table_regions=ALL_SIDO)
    assert check is not None and check.kind == "region_whole"


def test_single_sido_table_still_catches_a_swap():
    """한 시도 전용 표 조건은 전체 판정만 막는다: 다른 시도 라벨을 읽었으면 region_swap은 그대로 걸린다."""
    answer = answered(cell("f1", {"행정구역별": "부산광역시", "항목": "혼인 건수"}, 9120.0, unit="건"))
    check = region_conflict("2024년 경상남도 혼인 건수는?", ["경상남도"], answer, table_regions={"경상남도"})
    assert check == RegionCheck("region_swap", ["경상남도"], ["부산광역시"])


def test_table_without_region_class_is_not_judged():
    answer = answered(cell("f1", {"성별": "계", "항목": "출생아 수"}))
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], answer, table_regions=ALL_SIDO) is None


def test_not_judged_without_table_regions_or_when_table_lacks_asked_sido():
    answer = answered(place("f1", "부산광역시"))
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], answer, table_regions=None) is None
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], answer, table_regions={"부산광역시"}) is None


def test_not_judged_without_asked_or_when_not_answered():
    assert region_conflict("출생아 수는?", [], answered(place("f1", "부산광역시")), table_regions=ALL_SIDO) is None
    assert region_conflict("출생아 수는?", None, answered(place("f1", "부산광역시")), table_regions=ALL_SIDO) is None
    assert region_conflict("대구 출생아 수는?", ["대구광역시"], refused_answer(), table_regions=ALL_SIDO) is None


# ---------------------------------------------------------------- S2 detect_kinds / calc_gap


@pytest.mark.parametrize("question, kinds", [
    ("인구가 100만 명 넘는 시도는 몇 곳이야?", ["count"]),
    ("혼인 건수가 늘어난 시도는 몇 곳이야?", ["count"]),
    ("출생아 수가 1만 명 이상인 지역은 몇 개 있어?", ["count"]),
    ("2024년 출생아 수가 2만 명보다 많은 시도는 몇 개야?", ["count"]),
    ("인구 50만 이상인 시는 몇 개야?", ["count"]),
    ("인구가 감소한 나라는 몇 개국이야?", ["count"]),
    ("1인 가구가 10만 가구를 넘는 곳은 몇 군데야?", ["count"]),
    ("출생아가 1만 명 미만인 지역 수를 알려줘", ["count"]),  # COUNT_OVER
    ("인구 100만 넘는 시도 수는?", ["count"]),  # COUNT_OVER
    ("혼인 건수가 줄어든 기간은 몇 개월인지 알려줘", []),  # 몇 개월은 기간
    ("상위 몇 개 시도의 인구 합계는?", []),  # 조건 말 없음
    ("인구 50만 이상인 시는 몇 개고 그 인구 합계는?", []),  # 뒤에 다른 계산이 옴
    ("3년 연속 출생아 수가 증가한 시도는?", ["streak"]),
    ("연속 5년 감소한 시도는?", ["streak"]),
    ("출생아가 연속으로 늘었어?", []),
    ("하루 평균 출생아 수는?", ["per_day"]),
    ("남자 인구는 여자 인구의 몇 배야?", ["ratio"]),
    ("구별 평균 1인 가구 수는 얼마야?", ["district_avg"]),
])
def test_detect_kinds(question, kinds):
    assert detect_kinds(question) == kinds


@pytest.mark.parametrize("question", [
    "1인 가구의 평균 사용방수는 몇 개야?",  # 표의 값(평균 사용방수, 단위 개)을 읽는 단순 조회
    "고령친화 용품 제조업 사업체는 서울에 몇 개 있어?",  # 사업체 수 조회: 조건 말 없음
    "서울의 구수는 몇 개야?",  # 행정구역수 조회: 조건 말 없음
    "종사자 10인 이상 고령친화 용품 제조업 사업체는 몇 개야?",  # 조건은 있지만 세는 대상이 지역·분류가 아님
])
def test_plain_lookups_with_myeot_gae_are_not_count(question):
    """리뷰 B1: '몇 개'라도 조건 말 + 지역·분류 대상이 함께 있어야 개수 세기다."""
    assert "count" not in detect_kinds(question)


COUNT_Q = "출생아가 1만 명 미만인 지역 수를 알려줘"
CITY_Q = "인구 50만 이상인 시는 몇 개야?"


@pytest.mark.parametrize("question, kind", [(COUNT_Q, "count"), ("3년 연속 출생아 수가 증가한 시도는?", "streak")])
def test_count_and_streak_without_a_count_cell_are_not_done(question, kind):
    answer = answered(place("f1", "대구광역시"), place("f2", "부산광역시", 30000.0))
    gap = calc_gap(question, answer, ("count", "streak"))
    assert isinstance(gap, CalcGap) and gap.kind == kind
    assert gap.record() == {"kind": f"calc_{kind}"}


@pytest.mark.parametrize("fact, expected", [
    (cell("f1", {"행정구역별": "전국", "항목": "시수"}, 75.0, unit="개"), True),  # 행정구역수 표: 단위 개
    (cell("f1", {"항목": "사례수"}, 412.0, unit=None), True),  # 단위 없음 + 라벨이 '수'로 끝남
    (cell("f1", {"행정구역별": "서울특별시", "항목": "구수"}, 25.0, unit=None), True),
    (cell("f1", {"항목": "총인구수"}, 51200000.0, unit="명"), False),  # '수'로 끝나도 사람 단위
    (cell("f1", {"항목": "1인 가구 수"}, 7800000.0, unit="가구"), False),
    (cell("f1", {"항목": "총인구"}, 51200000.0, unit=None), False),  # '수'로 끝나지 않음
])
def test_count_cell(fact, expected):
    assert count_cell(fact) is expected


def test_count_question_answered_from_a_count_cell_passes():
    """'인구 50만 이상인 시는 몇 개야?'를 행정구역수 칸(시수, 단위 개)으로 답했으면 그 값이 답이다."""
    answer = answered(cell("f1", {"행정구역별": "전국", "항목": "시수"}, 75.0, unit="개"))
    assert calc_done("count", answer)
    assert calc_gap(CITY_Q, answer, ("count",)) is None
    survey = answered(cell("f1", {"항목": "사례수"}, 412.0, unit=None))
    assert calc_gap("종사자가 10명 이상인 곳은 몇 곳이야?", survey, ("count",)) is None


def test_count_question_answered_from_a_population_cell_is_refused():
    answer = answered(cell("f1", {"행정구역별": "전국", "항목": "총인구수"}, 51200000.0, unit="명"))
    assert not calc_done("count", answer)
    gap = calc_gap(CITY_Q, answer, ("count",))
    assert gap is not None and gap.kind == "count"
    new, record = apply_checks(CITY_Q, [], answer, region_check=False, calc_kinds=("count",))
    assert new.outcome == "refused" and record == {"kind": "calc_count"}


def test_count_cell_only_counts_when_it_was_read():
    """칸이 아닌(source_ref 없는, 계산한) 사실은 단위가 '개'여도 답이 읽은 개수 칸이 아니다.
    (값이 있는 사실은 source_ref나 derivation이 있어야 한다: Fact 계약)"""
    unread = Fact(id="f9", value=75.0, unit="개", dims={"항목": "시수"}, derivation="f1 / 2", round=0)
    answer = answered(cell("f1", {"항목": "총인구"}, 51200000.0), extra=(unread,))
    assert not calc_done("count", answer)


def test_available_names_periods_and_labels_without_values():
    answer = answered(place("f1", "대구광역시", 48213.0), place("f2", "부산광역시", 30117.0))
    gap = calc_gap(COUNT_Q, answer, ("count",))
    assert gap is not None and gap.available
    assert "2024년" in gap.available and "대구광역시" in gap.available and "부산광역시" in gap.available
    for value in ("48213", "48,213", "30117", "30,117"):
        assert value not in gap.available


def test_available_drops_whole_labels():
    answer = answered(cell("f1", {SIDO_KEY: "전국", "성별": "계", "항목": "출생아 수"}),
                      cell("f2", {SIDO_KEY: "합계", "항목": "출생아 수"}, period="2023"))
    text = available_text(answer)
    assert text == "2023~2024년 출생아 수 값은 보여 드릴 수 있습니다."
    assert "전국" not in text and "계" not in text


def test_per_day_done_only_when_read_label_is_daily():
    q = "하루 평균 출생아 수는?"
    yearly = answered(cell("f1", {"항목": "연간 출생아 수"}))
    daily = answered(cell("f1", {"항목": "일평균 출생아 수"}))
    gap = calc_gap(q, yearly, ("per_day",))
    assert gap is not None and gap.kind == "per_day"
    assert calc_gap(q, daily, ("per_day",)) is None


RATIO_Q = "남자 인구는 여자 인구의 몇 배야?"
MEN, WOMEN = cell("f1", {"성별": "남자"}, 52000.0), cell("f2", {"성별": "여자"}, 48000.0)


def test_ratio_not_done_with_counts_and_an_average():
    avg = Fact(id="f3", value=50000.0, unit="명", derivation="(f1 + f2) / 2", round=0)
    gap = calc_gap(RATIO_Q, answered(MEN, WOMEN, avg), ("ratio",))
    assert gap is not None and gap.kind == "ratio"


@pytest.mark.parametrize("answer", [
    answered(MEN, WOMEN, Fact(id="f3", value=1.08, unit=None, derivation="f1 / f2", round=2)),
    answered(MEN, WOMEN, Fact(id="f3", value=52.0, unit="%", derivation="f1 * 100", round=1)),
    answered(cell("f1", {"항목": "인구 증가율"}, 0.4, unit="%p")),
    answered(cell("f1", {"항목": "남녀 비율"}, 1.1, unit=None)),
], ids=["division", "percent_unit", "pp_unit", "ratio_label"])
def test_ratio_done(answer):
    assert calc_gap(RATIO_Q, answer, ("ratio",)) is None


DISTRICT_Q = "구별 평균 1인 가구 수는 얼마야?"
TOWNS = [cell(f"f{n}", {"시군구별": name}, 3000.0 + n, unit="가구")
         for n, name in enumerate(["가온구", "나린구", "다솜구"], 1)]


def test_district_avg_not_done_with_plain_cells():
    gap = calc_gap(DISTRICT_Q, answered(*TOWNS), ("district_avg",))
    assert gap is not None and gap.kind == "district_avg"


def test_district_avg_done_with_average_derivation_or_note():
    avg = Fact(id="f4", value=3002.0, unit="가구", derivation="(f1 + f2 + f3) / 3", round=0)
    noted = Fact(id="f5", note="세 구의 평균")
    assert calc_gap(DISTRICT_Q, answered(*TOWNS, avg), ("district_avg",)) is None
    assert calc_gap(DISTRICT_Q, answered(*TOWNS, extra=(noted,)), ("district_avg",)) is None


def test_kinds_not_switched_on_are_ignored():
    answer = answered(place("f1", "대구광역시"))
    assert calc_gap(COUNT_Q, answer, ("ratio",)) is None
    assert calc_gap(COUNT_Q, answer, ()) is None
    assert calc_gap(COUNT_Q, refused_answer(), ("count",)) is None


def test_parse_calc_check():
    assert parse_calc_check("off") == ()
    assert parse_calc_check("") == ()
    assert parse_calc_check("on") == ("count", "streak")
    assert parse_calc_check("count,ratio") == ("count", "ratio")
    assert parse_calc_check(" Count , ratio ") == ("count", "ratio")
    with pytest.raises(ValueError):
        parse_calc_check("count,median")


# ---------------------------------------------------------------- refused / apply_checks / calc_refused


def assert_no_numbers(new: StatAnswer) -> None:
    assert new.parts == [] and new.result.facts == []
    assert not any(isinstance(p, FactPart) for p in new.parts)


def test_refused_text_is_the_message_only():
    """대신 보여 줄 것은 refusal.available에만 둔다(화면이 따로 보여 주므로 text에 붙이면 두 번 나온다)."""
    new = refused(answered(place("f1", "대구광역시")), "out_of_scope", "계산하지 못했습니다.", "2024년 대구광역시 값")
    assert new.text == "계산하지 못했습니다." == new.refusal.message
    assert new.refusal.available == "2024년 대구광역시 값" and "대구광역시" not in new.text
    assert new.source == SRC
    assert_no_numbers(new)


def test_apply_region_swap_refuses_without_the_read_value_or_region():
    answer = answered(place("f1", "부산광역시", 48213.0))
    new, record = apply_checks("대구 2024년 출생아 수는?", ["대구광역시"], answer, region_check=True,
                               table_regions=ALL_SIDO)
    assert new.outcome == "refused" and new.refusal.reason == "class_mismatch"
    assert "대구광역시" in new.text and new.text == new.refusal.message
    assert "48,213" not in new.text and "48213" not in new.text and "부산광역시" not in new.text
    assert record == {"kind": "region_swap", "asked": ["대구광역시"], "read": ["부산광역시"]}
    assert new.source == SRC
    assert_no_numbers(new)


def test_apply_calc_gap_refuses_out_of_scope_with_available():
    answer = answered(place("f1", "대구광역시", 48213.0))
    new, record = apply_checks(COUNT_Q, [], answer, region_check=False, calc_kinds=("count",))
    assert new.outcome == "refused" and new.refusal.reason == "out_of_scope"
    assert new.text == new.refusal.message == CALC_REFUSAL.format(what=CALC_TEXT["count"])
    assert new.refusal.available and new.refusal.available not in new.text
    assert "48,213" not in new.text and "48213" not in new.text
    assert record == {"kind": "calc_count"}
    assert_no_numbers(new)


def test_apply_runs_region_before_calc():
    """S1 → S2 순서: 둘 다 걸리면 지역 거절이 먼저다."""
    answer = answered(place("f1", "부산광역시"))
    new, record = apply_checks("대구에서 출생아가 1만 명 미만인 지역 수를 알려줘", ["대구광역시"], answer,
                               region_check=True, calc_kinds=("count",), table_regions=ALL_SIDO)
    assert new.refusal.reason == "class_mismatch" and record["kind"] == "region_swap"


def test_apply_region_check_off_skips_s1():
    answer = answered(place("f1", "부산광역시"))
    assert apply_checks("대구 출생아 수는?", ["대구광역시"], answer, region_check=False,
                        table_regions=ALL_SIDO) is None


def test_apply_nothing_found_returns_none():
    answer = answered(place("f1", "대구광역시"))
    assert apply_checks("대구 출생아 수는?", ["대구광역시"], answer, region_check=True, calc_kinds=("count", "streak"),
                        table_regions=ALL_SIDO) is None


def test_calc_refused_only_for_the_s2_refusal():
    calc, _ = apply_checks(COUNT_Q, [], answered(place("f1", "대구광역시")), region_check=False,
                           calc_kinds=("count",))
    region, _ = apply_checks("대구 출생아 수는?", ["대구광역시"], answered(place("f1", "부산광역시")),
                             region_check=True, table_regions=ALL_SIDO)
    assert calc_refused(calc)
    assert not calc_refused(region)  # 지역 거절(class_mismatch)
    assert not calc_refused(refused_answer("no_period", "2030년 자료는 없습니다."))
    # 실전 1 자신의 out_of_scope 거절(다른 문장)은 S2 거절이 아니다
    assert not calc_refused(refused_answer("out_of_scope", NOT_IN_CATALOG_TEXT))
    assert not calc_refused(refused_answer("out_of_scope", "제공된 표 범위 밖의 질문입니다."))
    assert not calc_refused(answered(place("f1", "대구광역시")))
    assert not calc_refused(None)



def test_check_refused_reads_the_phase_1_check_span_only():
    """T3-120 R1: 실전 1 plan_check.result 단계 span의 check.final이 refused:로 시작할 때만 (shadow의 would_refuse는 아님)."""
    def out(**attributes):
        return StatOutput(answer=refused_answer("no_item"),
                          spans=[{"name": "plan_check.result", "start_ms": 0.0, "duration_ms": 0.0, "status": "ok",
                                  "attributes": attributes}])

    assert check_refused(out(**{"check.final": "refused:cell"}))
    assert check_refused(out(**{"check.final": "refused:missing_step"}))
    assert not check_refused(out(**{"check.final": "would_refuse:cell"}))
    assert not check_refused(out(**{"check.final": "kept_doubt"}))
    assert not check_refused(out())
    assert not check_refused(StatOutput(answer=refused_answer("no_item")))  # 스위치 off: span 없음
    assert not check_refused(None)


# ---------------------------------------------------------------- summarize_stat 툴


def stat_output() -> StatOutput:
    answer = answered(place("f1", "부산광역시", 48213.0))
    chart = ChartSpec(kind="bar", title="가상 출생아 수", unit="명", fact_ids=["f1"],
                      series=[ChartSeries(name="출생아 수", points=[
                          ChartPoint(label="부산광역시", value=48213.0, display="48,213명", fact_id="f1")])])
    return StatOutput(answer=answer, chart=chart, spans=[{"name": "compose", "status": "ok"}])


def call(tool, question: str, regions: list[str] | None = None):
    args = {"question": question, "table_key": "101_DT_FAKE1"}
    if regions is not None:
        args["regions"] = regions
    msg = tool.invoke({"name": "summarize_stat", "args": args, "id": "1", "type": "tool_call"})
    content = msg.content if isinstance(msg.content, dict) else json.loads(msg.content)
    return content, msg.artifact


def test_tool_with_both_switches_off_is_unchanged():
    out = stat_output()
    tool = make_summarize_stat_tool(STAT_LLM, summarize=lambda *a, **k: out, regions_of=lambda key: ALL_SIDO)
    content, artifact = call(tool, "대구 출생아 수는?", ["대구광역시"])
    assert content == out.answer.model_dump(mode="json")
    assert artifact is out


def test_tool_region_check_on_refuses_a_swap_and_records_the_check():
    out = stat_output()
    tool = make_summarize_stat_tool(STAT_LLM, summarize=lambda *a, **k: out, region_check=True, sigungu=SIGUNGU,
                                    regions_of=lambda key: ALL_SIDO)
    content, artifact = call(tool, "대구 출생아 수는?", ["대구광역시"])
    assert content["outcome"] == "refused" and content["refusal"]["reason"] == "class_mismatch"
    assert content["text"] == content["refusal"]["message"]
    assert artifact.chart is None and artifact.answer.outcome == "refused"
    assert artifact.spans[0] == {"name": "compose", "status": "ok"}
    last = artifact.spans[-1]
    assert last["name"] == "answer_check"
    assert json.loads(last["attributes"]["answer_check"])["kind"] == "region_swap"


def test_tool_without_table_regions_changes_nothing():
    out = stat_output()
    tool = make_summarize_stat_tool(STAT_LLM, summarize=lambda *a, **k: out, region_check=True,
                                    regions_of=lambda key: None)
    content, artifact = call(tool, "대구 출생아 수는?", ["대구광역시"])
    assert content == out.answer.model_dump(mode="json") and artifact is out


def test_tool_calc_check_refuses_a_count_question():
    out = stat_output()
    tool = make_summarize_stat_tool(STAT_LLM, summarize=lambda *a, **k: out, calc_kinds=("count", "streak"))
    content, artifact = call(tool, COUNT_Q)
    assert content["outcome"] == "refused" and content["refusal"]["reason"] == "out_of_scope"
    assert artifact.chart is None
    assert json.loads(artifact.spans[-1]["attributes"]["answer_check"]) == {"kind": "calc_count"}


def test_tool_does_not_check_an_answer_that_is_not_answered():
    """답함이 아니면 그대로 돌려주고 표 시도 조회(regions_of)도 하지 않는다."""
    out = StatOutput(answer=refused_answer("no_period", "2030년 자료는 없습니다."), spans=[{"name": "compose"}])
    looked: list[str] = []
    tool = make_summarize_stat_tool(STAT_LLM, summarize=lambda *a, **k: out, region_check=True,
                                    calc_kinds=("count",), regions_of=lambda key: looked.append(key) or ALL_SIDO)
    content, artifact = call(tool, "2030년 대구 출생아 수는?", ["대구광역시"])
    assert artifact is out and content == out.answer.model_dump(mode="json") and looked == []
