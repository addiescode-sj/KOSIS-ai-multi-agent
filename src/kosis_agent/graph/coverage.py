"""답이 질문의 요구를 다 덮었는가: 코드 검사 (T3-100, plans/T3-93-e2e-root-cause.md 3D).

실전 1의 numbers_verified는 "고른 셀의 숫자·산술이 맞다"는 뜻이지 "질문이 요구한 값을 다 계산했다"는 뜻이 아니다.
여기서는 두 가지만 본다(LLM 없음).
- 연도: 질문의 명시 연도(범위는 펼침, 연도 목록 포함)와 상대 시점("작년")이 답의 사실(facts) 기간에 있는가.
  "90년생"·"1990~1995년생" 같은 출생 연도는 기간이 아니라 빼고, "최근 N년"·"작년 대비"는 표의 최신 시점 기준이라 보지 않는다.
  사실에 기간이 하나도 없으면 판단하지 않는다(모름).
- 표: 표 여러 개를 함께 물었는데 답의 출처(sources)가 그보다 적은가.

표 키(tables.csv key)와 답의 출처(tbl_id)는 형식이 달라 서로 대조하지 않고 개수만 본다.
"""

from __future__ import annotations

import re
from datetime import date

from kosis_agent.graph.queries import relative_years
from kosis_ai.schemas import StatAnswer

YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)\s*년(?!\s*생|도?생)")
BORN = re.compile(r"(?<!\d)(?:19|20)\d\d\s*(?:~|-|부터)\s*(?:19|20)?\d\d\s*년\s*생")
RANGE = re.compile(r"(?<!\d)((?:19|20)\d\d)\s*년?\s*(?:부터|~|-)\s*((?:19|20)\d\d)\s*년(?:\s*까지)?")
MAX_SPAN = 30  # 이보다 긴 범위는 펼치지 않는다
# 범위의 모든 해를 요구하는 말. 없으면("2010년부터 2020년까지 얼마나 늘었어") 범위의 양 끝 해만 요구한 것으로 본다
EVERY_YEAR = re.compile(r"추이|추세|변화|변했|변동|연도별|해마다|매년|각\s*연도|흐름")


def required_years(question: str, today: date | None = None) -> set[int]:
    """질문이 값을 요구한 연도. 범위("2023년부터 2025년까지")는 추이·연도별을 물을 때만 모든 해로 펼치고, 아니면 양 끝 해다."""
    text = BORN.sub(" ", question)
    years = {int(y) for y in YEAR.findall(text)}
    for start, end in RANGE.findall(text):
        a, b = int(start), int(end)
        years |= {a, b}  # "2015~2020년"의 2015에는 "년"이 없어 YEAR가 잡지 못한다
        if a < b and b - a <= MAX_SPAN and EVERY_YEAR.search(text):
            years |= set(range(a, b + 1))
    return years | relative_years(text, today or date.today())


def answered_years(answer: StatAnswer) -> set[int]:
    """답의 사실 기간에 나오는 연도("2024", "202403", "2024.03" → 2024)."""
    return {int(m.group(0)) for f in answer.result.facts if f.period
            for m in [re.match(r"(?:19|20)\d\d", f.period)] if m}


def check(question: str, answer: StatAnswer, table_keys: list[str], today: date | None = None) -> dict:
    """{"missing_years": [빠진 연도…], "missing_tables": 읽지 못한 표 수}. 답하지 않은 답은 검사하지 않는다."""
    if answer.outcome != "answered":
        return {"missing_years": [], "missing_tables": 0}
    found = answered_years(answer)
    missing_years = sorted(required_years(question, today) - found) if found else []
    read = len(answer.sources) or 1
    missing_tables = max(len(table_keys) - read, 0) if len(table_keys) >= 2 else 0
    return {"missing_years": [str(y) for y in missing_years], "missing_tables": missing_tables}
