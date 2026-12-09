"""T3-124 decomposition grading: position matching, condition error kinds, the T5 dependency rule (no data files)."""

from types import SimpleNamespace

import pytest

from evals.builders.decompose import items
from evals.evaluators import decompose as dec
from evals.schemas import DecomposeItem, DecomposeSub

REGIONS = {"서울": "서울특별시", "부산": "부산광역시"}


def fake_parse(text: str):
    import re

    years = [int(y) for y in re.findall(r"(\d{4})년", text)]
    return SimpleNamespace(years=years, period_start=str(years[0]) if years else None,
                           period_end=str(years[-1]) if years else None, recent=False,
                           regions=[v for k, v in REGIONS.items() if k in text])


def item(subs, op=None, kind="T2_complete_each"):
    return DecomposeItem(id="X", type=kind, turns=["q"], subs=subs, op=op)


TWO = [DecomposeSub(measure="출생아", period="2024", regions=["서울특별시"]),
       DecomposeSub(measure="외국인주민", period="2023", regions=["부산광역시"])]


def test_a_right_split_passes():
    row = dec.grade(item(TWO), ["2024년 서울 출생아 수는?", "2023년 부산 외국인주민 수는?"], None, fake_parse)
    assert row["passed"] and row["sub_errors"] == [{}, {}]


def test_another_parts_region_is_extra_and_a_lost_year_is_missing():
    row = dec.grade(item(TWO), ["2024년 서울 출생아 수는?", "서울 부산 외국인주민 수는?"], None, fake_parse)
    assert not row["passed"]
    assert row["sub_errors"][1] == {"period": "missing", "regions": "wrong"}
    gold = [TWO[0], DecomposeSub(measure="외국인주민", period="2023")]  # 전국: no 시도
    row = dec.grade(item(gold), ["2024년 서울 출생아 수는?", "2023년 서울 외국인주민 수는?"], None, fake_parse)
    assert row["sub_errors"][1] == {"regions": "extra"}


def test_parts_are_matched_by_position_not_by_overlap():
    # swapped order: overlap matching would call this right; position matching flags both parts
    row = dec.grade(item(TWO), ["2023년 부산 외국인주민 수는?", "2024년 서울 출생아 수는?"], None, fake_parse)
    assert not row["passed"] and all(row["sub_errors"])


def test_a_different_count_fails_without_condition_scores():
    row = dec.grade(item(TWO), ["2024년 서울 출생아 수는? 그리고 2023년 부산 외국인주민 수는?"], None, fake_parse)
    assert not row["count_ok"] and row["sub_errors"] == []


def test_not_split_turns_grade_the_count_only():
    one = item([DecomposeSub(measure="")], kind="T3_same_table")
    assert dec.grade(one, ["서울과 부산의 2024년 출생아 수"], None, fake_parse)["passed"]
    assert not dec.grade(one, ["2024년 서울 출생아 수", "2024년 부산 출생아 수"], None, fake_parse)["passed"]


def test_a_part_waiting_for_another_fails_until_a_splitter_marks_it():
    gold = [DecomposeSub(measure="출생아", period="2024"), DecomposeSub(measure="외국인주민", period="2024", region_from=0)]
    row = dec.grade(item(gold, kind="T5_depends"), ["2024년 출생아 수 가장 많은 시도", "2024년 그 시도 외국인주민 수"], None, fake_parse)
    assert row["conditions_ok"] and not row["depends_ok"] and not row["passed"]


def test_out_of_scope_parts_grade_the_measure_word_only():
    gold = [TWO[0], DecomposeSub(measure="날씨", out_of_scope=True)]
    assert dec.grade(item(gold), ["2024년 서울 출생아 수", "2024년 서울 내일 날씨"], None, fake_parse)["passed"]


def test_op_and_sex_scenario_readers():
    assert not dec.grade(item(TWO, op="diff"), ["2024년 서울 출생아 수", "2023년 부산 외국인주민 수"], None, fake_parse)["op_ok"]
    assert dec.sex_of("2024년 여성 출생아") == "여" and dec.sex_of("남자와 여자") == "남여"
    assert dec.scenario_of("중위 추계 2050년") == "중위" and dec.scenario_of("2050년 총인구 전망") == "proj"


@pytest.mark.parametrize("kind", sorted({i.type for i in items()}))
def test_every_type_has_six_items(kind):
    assert sum(i.type == kind for i in items()) == 6
