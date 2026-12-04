"""T3-72 검색용 · 계산용 문장 (plans/T3-72.md): 한 번 생성하고, 검사를 통과한 문장만 각 단계에서 원문을 대체한다.

- 생성: react.Judge.rewrite_queries (Qwen 1회, JSON 한 줄, 표 이름은 입력에 없음)
- 검사: broken (LLM 없음). 낱말은 자유롭게 바꿔도 되지만 조건은 보존해야 한다. react.grounded는 원문에 없는 낱말을
  하나라도 쓰면 버려서 재작성이 사실상 동작하지 않았다(11/29 e2e: 14번 중 12번 원문 그대로).
- 두 문장은 따로 검사한다. 한쪽이 걸리면 그 단계만 원문을 쓴다.

검사 낱말 목록은 닫힌 일반 목록이다(특정 문항 · 표에 맞춘 낱말을 넣지 않는다). 실전 1 신뢰 신호
(vendor/phase1 kosis_chat/analyze/confidence.py, T1-34)와 같은 종류를 본다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from typing import Literal

from kosis_agent.graph.react import Judge, safe
from kosis_rag.parse.schemas import ParsedQuery

Kind = Literal["search", "calc"]

YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
# 오늘 기준 상대 시점. "최근" · "요즘"은 표의 최신 시점 기준이라 연도로 바꾸지 않는다(실전 2 parse.RECENT와 같은 해석).
_FIXED = ((re.compile(r"올해|금년"), 0), (re.compile(r"(?<!재)작년|지난해|전년도"), -1), (re.compile(r"재작년"), -2),
          (re.compile(r"내년"), 1))
_AGO = r"전(?!국|체|부|반|후|년|월|세|기)"  # "N년 전"의 전. 전국 · 전체 · 전반기 같은 낱말의 첫 글자는 아니다
_YEARS_AGO = re.compile(rf"(?<!\d)(\d{{1,3}})\s*년\s*{_AGO}")
# 비교 기준으로 쓰인 상대 시점("작년 대비", "전년보다"): 기준 기간에 대한 상대값이라 오늘 기준 연도로 바꾸면 뜻이 달라진다.
# "재작년과 비교"의 "작년과 비교"는 이 말이 아니다(재작년은 _FIXED가 연도로 읽는다).
_COMPARED = re.compile(r"((?<!재)작년|지난해|전년도?|전월|전분기|전기)\s*(대비|보다|에\s*비해|과\s*비교|와\s*비교)")
# 두 자리 연도. 기간(20년 동안) · 경과(20년 전) · 범위(20년 이상)는 연도가 아니다.
_TWO_DIGIT = re.compile(rf"(?<!\d)'?(\d{{2}})년(?!\s*(?:{_AGO}|간|동안|째|차|이상|이하|미만|초과|마다|만에|넘|가량|정도))")

_EXCLUDE = re.compile(r"제외|빼고|빼면|뺀|말고|아닌|외한")
_BOUNDS = ("이상", "이하", "미만", "초과")
_SEX = {"남": re.compile(r"남자|남성|남녀"), "여": re.compile(r"여자|여성|남녀")}
_AGE_WORDS = ("영유아", "유소년", "아동", "청소년", "청년", "중장년", "노인", "고령")


def relative_years(source: str, today: date) -> set[int]:
    """source의 상대 시점 말 · 두 자리 연도가 가리키는 연도. 재작성 문장에 새로 나와도 되는 연도는 이것뿐이다."""
    if _COMPARED.search(source):
        return set()
    out = {today.year + shift for pattern, shift in _FIXED if pattern.search(source)}
    out |= {today.year - int(n) for n in _YEARS_AGO.findall(source)}
    for yy in _TWO_DIGIT.findall(source):
        out.add((2000 if int(yy) <= today.year % 100 else 1900) + int(yy))
    return out


def _bare(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def grounded(years, source: str, previous: str | None) -> list:
    """재작성이 근거(react.YearBasis)를 밝힌 새 연도 가운데 근거가 확인되는 것(12/3, T3-104).

    해석("한 살 어린" → 2006)은 모델이 한다. 코드는 근거만 본다: base가 원문이나 직전 질문에 그대로 있고 그 안의 연도가
    하나 이상이며, phrase가 이번 질문(source)에 그대로 있을 것. 계산 자체(2005 → 2006)는 확인하지 않는다."""
    texts = (_bare(source), _bare(previous or ""))
    out = []
    for basis in years or ():
        base, phrase = _bare(getattr(basis, "base", "")), _bare(getattr(basis, "phrase", ""))
        if not base or not phrase or not YEAR.search(base):
            continue
        if any(base in t for t in texts) and phrase in texts[0]:
            out.append(basis)
    return out


def _consumed(source: str) -> set[str]:
    """연도로 바뀌면서 사라져도 되는 원문 숫자: 'N년 전'의 N, 두 자리 연도."""
    return set(_YEARS_AGO.findall(source)) | set(_TWO_DIGIT.findall(source))


def broken(text: str, source: str, *, parse: Callable[[str], ParsedQuery], today: date, kind: Kind,
           previous: str | None = None, years=None) -> str | None:
    """재작성 문장 text가 원문 source의 조건을 지키지 못한 이유(코드 이름). 지켰으면 None.

    years = 재작성이 밝힌 새 연도의 근거(react.YearBasis 목록). 근거가 확인된 연도는 새로 나와도 되고, 그 근거 말의 숫자("2년 뒤"의 2)는 사라져도 된다(grounded).

    previous = 직전 질문(멀티턴). 이어 묻는 말은 직전 질문의 연도 · 숫자 · 지역을 가져올 수 있으므로 "새로 나와도 되는 것"에
    직전 질문의 것을 더한다. "빠지면 안 되는 것"은 이번 질문(source)의 것만 본다(이번 질문이 직전 조건을 바꿀 수 있다).

    - form     : 비었거나 여러 줄이거나 원문보다 지나치게 길다
    - year     : 명시 연도가 빠졌거나, 상대 시점 말로 설명되지 않는 연도가 새로 생겼다
    - number   : 원문 숫자가 빠졌거나 새 숫자가 생겼다(연도 계산으로 설명되는 것은 제외)
    - region   : 인식된 시도 집합이 달라졌다
    - condition: 제외 · 범위 · 성별 · 연령 말이 빠졌다 (calc만)
    """
    text = text.strip()
    before = previous or ""
    if not text or "\n" in text or len(text) > 2 * (len(source) + len(before)) + 10:
        return "form"
    allowed = relative_years(source, today) | relative_years(before, today) | set(map(int, YEAR.findall(before)))
    bases = grounded(years, source, previous)
    allowed |= {int(b.year) for b in bases}
    src_years, new_years = set(map(int, YEAR.findall(source))), set(map(int, YEAR.findall(text)))
    if not src_years <= new_years or not new_years - src_years <= allowed:
        return "year"
    src_nums, new_nums = set(re.findall(r"\d+", source)), set(re.findall(r"\d+", text))
    may_add = {str(y) for y in allowed} | set(re.findall(r"\d+", before))
    consumed = _consumed(source) | {n for b in bases for n in re.findall(r"\d+", b.phrase)}  # "2년 뒤"의 2
    if not src_nums - consumed <= new_nums or not new_nums - src_nums <= may_add:
        return "number"
    src_regions, new_regions = set(parse(source).regions), set(parse(text).regions)
    if not src_regions <= new_regions or not new_regions - src_regions <= (set(parse(before).regions) if before else set()):
        return "region"
    if kind == "calc":
        if _EXCLUDE.search(source) and not _EXCLUDE.search(text):
            return "condition"
        if any(word in source and word not in text for word in (*_BOUNDS, *_AGE_WORDS)):
            return "condition"
        if any(p.search(source) and not p.search(text) for p in _SEX.values()):
            return "condition"
    return None


MAX_PARTS = 3  # 실전 1이 한 번에 읽는 표 수 상한과 같다 (retrieval/search.py MAX_TOGETHER)


def part_broken(text: str, source: str, *, parse: Callable[[str], ParsedQuery], today: date,
                previous: str | None = None, years=None) -> str | None:
    """지표별 검색 문장 text가 원문 source에 없는 조건을 만들어 냈는가(이유 코드). 괜찮으면 None.

    지표별 문장은 원문의 일부만 담으므로 "빠지면 안 된다"는 검사는 하지 않고 "새로 생기면 안 된다"만 본다
    (broken의 form · year · number · region 가운데 추가 쪽). 후보를 찾는 데만 쓰이고 표를 고르는 2차 리랭커와 계산은
    원래 질문을 본다."""
    text = text.strip()
    before = previous or ""
    if not text or "\n" in text or len(text) > len(source) + len(before) + 10:
        return "form"
    allowed = relative_years(source, today) | relative_years(before, today) | set(map(int, YEAR.findall(before)))
    allowed |= {int(b.year) for b in grounded(years, source, previous)}
    if not set(map(int, YEAR.findall(text))) - set(map(int, YEAR.findall(source))) <= allowed:
        return "year"
    may_add = {str(y) for y in allowed} | set(re.findall(r"\d+", before))
    if not set(re.findall(r"\d+", text)) - set(re.findall(r"\d+", source)) <= may_add:
        return "number"
    extra = set(parse(text).regions) - set(parse(source).regions)
    if not extra <= (set(parse(before).regions) if before else set()):
        return "region"
    return None


def checked_parts(parts: list[str] | None, source: str, **check) -> tuple[list[str] | None, str | None]:
    """(지표별 검색 문장 2~3개 | None, 버린 이유 | None). 하나라도 검사에 걸리면 전부 버린다(일부만 쓰면 한 지표로 쏠린다)."""
    if not parts:
        return None, None
    kept = list(dict.fromkeys(p.strip() for p in parts))
    if not 2 <= len(kept) <= MAX_PARTS:
        return None, "count"
    for part in kept:
        if why := part_broken(part, source, **check):
            return None, why
    return kept, None


def _checked(text: str | None, source: str, **check) -> tuple[str | None, str | None]:
    """(대체할 문장 | None, 버린 이유 | None). None · 원문과 같은 문장은 대체하지 않는다."""
    if text is None or text.strip() == source.strip():
        return None, None
    why = broken(text, source, **check)
    return (None, why) if why else (text.strip(), None)


def rewrite_queries(question: str, *, judge: Judge | None, parse: Callable[[str], ParsedQuery],
                    today: date | None = None, previous: str | None = None, parts: bool = False) -> dict:
    """검색용 · 계산용 문장을 한 번에 만들고 검사한다. 판단 LLM이 없거나 실패하면 둘 다 None(각 단계가 원문을 쓴다).

    previous = 직전 질문(멀티턴에서 이어 묻는 말을 혼자 뜻이 통하는 문장으로 쓰는 데 쓴다). 새 대화면 None.

    Out: search_query · calc_query = 대체할 문장 또는 None, search_dropped · calc_dropped = 검사에 걸린 이유 또는 None,
         by = "llm" | "none", thought = LLM의 메모.
    """
    today = today or date.today()
    # T3-73 parts=True: 지표별 검색 문장(search_parts · parts_dropped)을 결과에 더한다. False면 결과 키가 이전과 같다
    more = {"search_parts": None, "parts_dropped": None} if parts else {}
    if parts:
        got = safe(lambda: judge.rewrite_queries(question, today, previous, parts=True)) if judge else None
    else:
        got = safe(lambda: judge.rewrite_queries(question, today, previous)) if judge else None
    if got is None:
        return {"search_query": None, "calc_query": None, "search_dropped": None, "calc_dropped": None,
                "by": "none", "thought": "", **more}
    if parts:
        kept, why = checked_parts(getattr(got, "search_parts", None), question, parse=parse, today=today,
                                  previous=previous, years=getattr(got, "years", None))
        more = {"search_parts": kept, "parts_dropped": why}
    search, search_why = _checked(got.search_query, question, parse=parse, today=today, kind="search", previous=previous,
                                  years=getattr(got, "years", None))
    calc, calc_why = _checked(got.calc_query, question, parse=parse, today=today, kind="calc", previous=previous,
                              years=getattr(got, "years", None))
    return {"search_query": search, "calc_query": calc, "search_dropped": search_why, "calc_dropped": calc_why,
            "by": "llm", "thought": got.thought, **more}
