"""Decomposition golden set (T3-124, plans/T3-124.md): hand-written turns by situation type, graded on the split only.

    python -m evals.builders.decompose        # writes evals/datasets/decompose_golden.jsonl

Every gold condition is written by hand here, not read with the phase 2 parse: the splitter borrows conditions with
that same parse, so a parse-made gold would miss what the splitter misses (review 4).

Measures are chosen so that the parts of a split turn live on different tables (출생아 101_DT_1B8000H, 외국인주민
110_TX_11025_A000_A, 1인 가구 101_DT_1JC1502, 인구밀도 101_DT_1B08024, 총인구 101_DT_1BPA002). Two measures of one
table ("출생아 수와 사망자 수") are T3: the turn must not be split. evals.tasks.decompose maps these words to the same
tables for the graph run, so a right split reaches the multi node with one table per part.
"""

from __future__ import annotations

from evals.schemas import DECOMPOSE_GOLDEN, DecomposeItem, DecomposeSub

SEOUL, BUSAN, DAEGU, INCHEON, GWANGJU, DAEJEON, ULSAN, GYEONGGI, JEJU = (
    "서울특별시", "부산광역시", "대구광역시", "인천광역시", "광주광역시", "대전광역시", "울산광역시", "경기도", "제주특별자치도")
BIRTH, FOREIGN, SINGLE, DENSITY, POP = "출생아", "외국인주민", "1인 가구", "인구밀도", "총인구"


def S(measure: str, period: str | None = None, *regions: str, sex=None, scenario=None, region_from=None,
      out=False) -> DecomposeSub:
    return DecomposeSub(measure=measure, period=period, regions=list(regions), sex=sex, scenario=scenario,
                        region_from=region_from, out_of_scope=out)


ONE = [S("")]  # not split: graded on the count only

# (type, turns, subs, op). A str turn is a one-turn item.
ITEMS: list[tuple[str, str | list[str], list[DecomposeSub], str | None]] = [
    # T1 a condition written once in front is shared by every part
    ("T1_shared_front", "2024년 서울 출생아 수와 외국인주민 수 알려줘", [S(BIRTH, "2024", SEOUL), S(FOREIGN, "2024", SEOUL)], None),
    ("T1_shared_front", "2023년 부산의 1인 가구 수, 인구밀도는?", [S(SINGLE, "2023", BUSAN), S(DENSITY, "2023", BUSAN)], None),
    ("T1_shared_front", "경기도 2022년 외국인주민 수랑 출생아 수는 몇이야?", [S(FOREIGN, "2022", GYEONGGI), S(BIRTH, "2022", GYEONGGI)], None),
    ("T1_shared_front", "2020년 대전 인구밀도하고 1인 가구 수 궁금해", [S(DENSITY, "2020", DAEJEON), S(SINGLE, "2020", DAEJEON)], None),
    ("T1_shared_front", "2024년 기준 인천 출생아 수 그리고 외국인주민 수", [S(BIRTH, "2024", INCHEON), S(FOREIGN, "2024", INCHEON)], None),
    ("T1_shared_front", "2021년 제주도의 1인 가구 수와 인구밀도를 각각 알려줘", [S(SINGLE, "2021", JEJU), S(DENSITY, "2021", JEJU)], None),
    # T2 each part is complete: nothing is shared
    ("T2_complete_each", "2024년 서울 출생아 수는? 그리고 2023년 부산 외국인주민 수는?", [S(BIRTH, "2024", SEOUL), S(FOREIGN, "2023", BUSAN)], None),
    ("T2_complete_each", "2023년 제주도 1인 가구는 몇 가구야? 그리고 2020년 전국 인구밀도는?", [S(SINGLE, "2023", JEJU), S(DENSITY, "2020")], None),
    ("T2_complete_each", "2022년 경기도 외국인주민 수 알려주고, 2024년 대구 출생아 수도 알려줘", [S(FOREIGN, "2022", GYEONGGI), S(BIRTH, "2024", DAEGU)], None),
    ("T2_complete_each", "2050년 총인구 전망은? 그리고 2024년 울산 출생아 수는?", [S(POP, "2050", scenario="proj"), S(BIRTH, "2024", ULSAN)], None),
    ("T2_complete_each", "2021년 광주 인구밀도는 얼마고, 2024년 전국 외국인주민은 몇 명이야?", [S(DENSITY, "2021", GWANGJU), S(FOREIGN, "2024")], None),
    ("T2_complete_each", "2024년 여자 출생아 수는? 그리고 2023년 서울 1인 가구 수는?", [S(BIRTH, "2024", sex="여"), S(SINGLE, "2023", SEOUL)], None),
    # T3 one table answers it (a comparison, or two measures of one table): do not split
    ("T3_same_table", "서울과 부산의 2024년 출생아 수", ONE, None),
    ("T3_same_table", "2024년 경기도와 서울의 외국인주민 수 비교해줘", ONE, None),
    ("T3_same_table", "2024년 전국 출생아 수와 사망자 수", ONE, None),
    ("T3_same_table", "2023년 출생아 수, 서울이랑 경기도 비교해줘", ONE, None),
    ("T3_same_table", "2020년과 2024년 서울 출생아 수 차이는?", ONE, None),
    ("T3_same_table", "2024년 남자와 여자 출생아 수", ONE, None),
    # T4 the parts' values are combined (combine_values)
    ("T4_compute", "2024년 서울 출생아 수와 외국인주민 수를 더하면?", [S(BIRTH, "2024", SEOUL), S(FOREIGN, "2024", SEOUL)], "sum"),
    ("T4_compute", "2023년 부산 1인 가구 수와 2023년 부산 외국인주민 수의 차이는?", [S(SINGLE, "2023", BUSAN), S(FOREIGN, "2023", BUSAN)], "diff"),
    ("T4_compute", "2024년 경기도 외국인주민 수는? 그리고 2024년 경기도 출생아 수는? 둘의 차이는?", [S(FOREIGN, "2024", GYEONGGI), S(BIRTH, "2024", GYEONGGI)], "diff"),
    ("T4_compute", "2024년 대구 외국인주민 수가 출생아 수의 몇 배야?", [S(FOREIGN, "2024", DAEGU), S(BIRTH, "2024", DAEGU)], "ratio"),
    ("T4_compute", "2022년 인천 1인 가구 수랑 외국인주민 수 합치면 몇이야?", [S(SINGLE, "2022", INCHEON), S(FOREIGN, "2022", INCHEON)], "sum"),
    ("T4_compute", "2023년 제주 외국인주민 수와 1인 가구 수, 둘을 더하면?", [S(FOREIGN, "2023", JEJU), S(SINGLE, "2023", JEJU)], "sum"),
    # T5 a later part needs an earlier part's answer (which 시도): run in order, not in parallel
    ("T5_depends", "2024년 출생아 수가 가장 많은 시도의 외국인주민 수는?", [S(BIRTH, "2024"), S(FOREIGN, "2024", region_from=0)], None),
    ("T5_depends", "2023년 1인 가구가 가장 적은 시도의 인구밀도는?", [S(SINGLE, "2023"), S(DENSITY, "2023", region_from=0)], None),
    ("T5_depends", "2024년 외국인주민이 제일 많은 곳의 출생아 수 알려줘", [S(FOREIGN, "2024"), S(BIRTH, "2024", region_from=0)], None),
    ("T5_depends", "2022년 인구밀도가 가장 높은 시도의 1인 가구 수는?", [S(DENSITY, "2022"), S(SINGLE, "2022", region_from=0)], None),
    ("T5_depends", "2024년 출생아 수가 가장 적은 시도에 사는 외국인주민은 몇 명이야?", [S(BIRTH, "2024"), S(FOREIGN, "2024", region_from=0)], None),
    ("T5_depends", "2022년 외국인주민 수 1위 시도의 1인 가구 수는?", [S(FOREIGN, "2022"), S(SINGLE, "2022", region_from=0)], None),
    # T6 a part points back at an earlier part ("그 지역", "거기", "같은 해")
    ("T6_inner_deixis", "2024년 서울 출생아 수는? 그리고 그 지역의 외국인주민 수는?", [S(BIRTH, "2024", SEOUL), S(FOREIGN, "2024", SEOUL)], None),
    ("T6_inner_deixis", "2023년 부산 1인 가구 수 알려주고, 거기 인구밀도도 알려줘", [S(SINGLE, "2023", BUSAN), S(DENSITY, "2023", BUSAN)], None),
    ("T6_inner_deixis", "2024년 경기도 외국인주민 수는 몇 명이고, 같은 해 같은 지역 출생아 수는?", [S(FOREIGN, "2024", GYEONGGI), S(BIRTH, "2024", GYEONGGI)], None),
    ("T6_inner_deixis", "2022년 대전 인구밀도는? 그 해 그곳의 1인 가구 수는?", [S(DENSITY, "2022", DAEJEON), S(SINGLE, "2022", DAEJEON)], None),
    ("T6_inner_deixis", "2024년 울산 출생아 수, 그리고 그 도시의 외국인주민 수", [S(BIRTH, "2024", ULSAN), S(FOREIGN, "2024", ULSAN)], None),
    ("T6_inner_deixis", "2021년 인천 1인 가구 수는? 그리고 2023년 그 지역 인구밀도는?", [S(SINGLE, "2021", INCHEON), S(DENSITY, "2023", INCHEON)], None),
    # T7 the next turn changes a condition of every part
    ("T7_turn_change_all", ["2024년 서울 출생아 수와 외국인주민 수 알려줘", "그럼 2023년은?"], [S(BIRTH, "2023", SEOUL), S(FOREIGN, "2023", SEOUL)], None),
    ("T7_turn_change_all", ["2023년 부산 1인 가구 수랑 인구밀도는?", "경기도는?"], [S(SINGLE, "2023", GYEONGGI), S(DENSITY, "2023", GYEONGGI)], None),
    ("T7_turn_change_all", ["2024년 대구 외국인주민 수와 출생아 수 알려줘", "2022년 기준으로도 알려줘"], [S(FOREIGN, "2022", DAEGU), S(BIRTH, "2022", DAEGU)], None),
    ("T7_turn_change_all", ["2022년 인천 1인 가구 수와 외국인주민 수는?", "서울은 어때?"], [S(SINGLE, "2022", SEOUL), S(FOREIGN, "2022", SEOUL)], None),
    ("T7_turn_change_all", ["2024년 제주 출생아 수, 외국인주민 수 알려줘", "2021년으로 바꿔서 다시 알려줘"], [S(BIRTH, "2021", JEJU), S(FOREIGN, "2021", JEJU)], None),
    ("T7_turn_change_all", ["2023년 광주 인구밀도와 1인 가구 수", "대전도 알려줘"], [S(DENSITY, "2023", DAEJEON), S(SINGLE, "2023", DAEJEON)], None),
    # T8 the next turn changes one part and asks for both again
    ("T8_turn_change_part", ["2024년 서울 출생아 수와 외국인주민 수 알려줘", "외국인주민 수는 2023년 걸로 바꿔서 둘 다 다시 보여줘"],
     [S(BIRTH, "2024", SEOUL), S(FOREIGN, "2023", SEOUL)], None),
    ("T8_turn_change_part", ["2023년 부산 1인 가구 수랑 인구밀도는?", "인구밀도만 2020년으로 해서 같이 알려줘"],
     [S(SINGLE, "2023", BUSAN), S(DENSITY, "2020", BUSAN)], None),
    ("T8_turn_change_part", ["2024년 경기도 출생아 수와 외국인주민 수", "출생아 수는 서울로 바꿔서 둘 다"],
     [S(BIRTH, "2024", SEOUL), S(FOREIGN, "2024", GYEONGGI)], None),
    ("T8_turn_change_part", ["2022년 대구 1인 가구 수와 외국인주민 수 알려줘", "두 번째 건 2024년으로 바꿔서 다시 둘 다 보여줘"],
     [S(SINGLE, "2022", DAEGU), S(FOREIGN, "2024", DAEGU)], None),
    ("T8_turn_change_part", ["2024년 인천 외국인주민 수랑 출생아 수", "첫 번째 것만 울산으로 바꿔 둘 다 알려줘"],
     [S(FOREIGN, "2024", ULSAN), S(BIRTH, "2024", INCHEON)], None),
    ("T8_turn_change_part", ["2021년 제주 인구밀도와 1인 가구 수는?", "1인 가구 수는 2023년으로 바꿔 두 개 다 다시"],
     [S(DENSITY, "2021", JEJU), S(SINGLE, "2023", JEJU)], None),
    # T9 one part is out of scope: split, so the answerable part is still answered
    ("T9_partial_out_of_scope", "2024년 서울 출생아 수랑 내일 서울 날씨 알려줘", [S(BIRTH, "2024", SEOUL), S("날씨", out=True)], None),
    ("T9_partial_out_of_scope", "2023년 부산 1인 가구 수는? 그리고 부산 맛집 추천해줘", [S(SINGLE, "2023", BUSAN), S("맛집", out=True)], None),
    ("T9_partial_out_of_scope", "2024년 경기도 외국인주민 수와 삼성전자 주가 알려줘", [S(FOREIGN, "2024", GYEONGGI), S("주가", out=True)], None),
    ("T9_partial_out_of_scope", "2022년 대전 인구밀도, 그리고 대전 날씨는 어때?", [S(DENSITY, "2022", DAEJEON), S("날씨", out=True)], None),
    ("T9_partial_out_of_scope", "2024년 출생아 수는 몇 명이고 오늘 환율은 얼마야?", [S(BIRTH, "2024"), S("환율", out=True)], None),
    ("T9_partial_out_of_scope", "2023년 제주 1인 가구 수랑 제주 여행 코스 알려줘", [S(SINGLE, "2023", JEJU), S("여행", out=True)], None),
    # T10 each part has its own period or cycle
    ("T10_period_each", "2025년 3월 서울 출생아 수와 2024년 서울 외국인주민 수", [S(BIRTH, "202503", SEOUL), S(FOREIGN, "2024", SEOUL)], None),
    ("T10_period_each", "2015~2024년 부산 출생아 수 추이와 2023년 부산 1인 가구 수", [S(BIRTH, "2015-2024", BUSAN), S(SINGLE, "2023", BUSAN)], None),
    ("T10_period_each", "2020년부터 2024년까지 경기도 외국인주민 수 변화, 그리고 2022년 경기도 인구밀도",
     [S(FOREIGN, "2020-2024", GYEONGGI), S(DENSITY, "2022", GYEONGGI)], None),
    ("T10_period_each", "2024년 서울 외국인주민 수랑 2025년 1월 서울 출생아 수 알려줘", [S(FOREIGN, "2024", SEOUL), S(BIRTH, "202501", SEOUL)], None),
    ("T10_period_each", "2025년, 2035년, 2045년 대구 총인구 전망과 2024년 대구 출생아 수",
     [S(POP, "2025,2035,2045", DAEGU, scenario="proj"), S(BIRTH, "2024", DAEGU)], None),
    ("T10_period_each", "2022년 광주 인구밀도와 2024년 광주 외국인주민 수", [S(DENSITY, "2022", GWANGJU), S(FOREIGN, "2024", GWANGJU)], None),
]


def items() -> list[DecomposeItem]:
    out, seen = [], {}
    for kind, turns, subs, op in ITEMS:
        n = seen[kind] = seen.get(kind, 0) + 1
        out.append(DecomposeItem(id=f"DC-{kind.split('_')[0]}-{n:02d}", type=kind,
                                 turns=[turns] if isinstance(turns, str) else turns, subs=subs, op=op))
    return out


def main() -> None:
    DECOMPOSE_GOLDEN.parent.mkdir(parents=True, exist_ok=True)
    rows = items()
    DECOMPOSE_GOLDEN.write_text("".join(i.model_dump_json(exclude_defaults=True) + "\n" for i in rows), encoding="utf-8")
    print(f"{len(rows)} items -> {DECOMPOSE_GOLDEN}")


if __name__ == "__main__":
    main()
