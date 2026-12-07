"""T3-72 검색용 문장 (plans/T3-72.md, T3-113): 한 번 생성하고 검색 단계에서 원문을 대체한다.

- 생성: react.Judge.rewrite_queries (Qwen 1회, JSON 한 줄, 표 이름은 입력에 없음)
- 검사: broken (LLM 없음). T3-113부터 검사에 걸려도 문장을 버리지 않고 이유만 기록한다(search_flagged).
  오타 지역("붓산" → 부산) · 이월 표시 없는 이어 묻기(직전 지역) · 상대 연도를 검사가 "새 조건"으로 보아 버리던 문장을
  쓰기 위해서다(12/7 사용자 QA). 문장이 망가진 form(비었음 · 여러 줄 · 지나치게 긺)만 계속 버린다.
- 계산용 문장(calc_query)은 만들지 않는다(T3-113): 실전 1이 고른 표의 이름으로 다시 쓴다(T3-112 table_rewrite).

검사 낱말 목록은 닫힌 일반 목록이다(특정 문항 · 표에 맞춘 낱말을 넣지 않는다). 실전 1 신뢰 신호
(vendor/phase1 kosis_chat/analyze/confidence.py, T1-34)와 같은 종류를 본다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date

from kosis_agent.graph.context import COMPARED_AFTER, absolute_year
from kosis_agent.graph.react import Judge, safe
from kosis_rag.parse.schemas import ParsedQuery

YEAR = re.compile(r"(?<!\d)((?:19|20)\d\d)(?!\d)")
# 오늘 기준 상대 시점. "최근" · "요즘"은 표의 최신 시점 기준이라 연도로 바꾸지 않는다(실전 2 parse.RECENT와 같은 해석).
# T3-114: 전년 · 전년도 · 이듬해 · "그 N년 전/뒤" · "N년 뒤"는 직전 질문 연도 기준이다(_anchored, context.absolute_year).
_FIXED = ((re.compile(r"올해|금년"), 0), (re.compile(r"(?<!재)작년|지난\s*해"), -1), (re.compile(r"재작년"), -2),
          (re.compile(r"내년"), 1))
_AGO = r"전(?!국|체|부|반|후|년|월|세|기)"  # "N년 전"의 전. 전국 · 전체 · 전반기 같은 낱말의 첫 글자는 아니다
_YEARS_AGO = re.compile(rf"(?<!그)(?<!그\s)(?<!\d)(\d{{1,3}})\s*년\s*{_AGO}")  # "그 3년 전"은 직전 연도 기준
_SHIFTED = re.compile(rf"(?<!\d)(\d{{1,2}})\s*년\s*(?:{_AGO}|앞|뒤|후)")  # 연도로 바뀌며 사라져도 되는 햇수
# 비교 기준으로 쓰인 상대 시점("작년 대비", "전년보다"): 기준 기간에 대한 상대값이라 오늘 기준 연도로 바꾸면 뜻이 달라진다.
# "재작년과 비교"의 "작년과 비교"는 이 말이 아니다(재작년은 _FIXED가 연도로 읽는다).
_COMPARED = re.compile(r"((?<!재)작년|지난\s*해|전년도?|전월|전분기|전기)" + COMPARED_AFTER)  # context와 같은 목록(T3-114)
# 두 자리 연도. 기간(20년 동안) · 경과(20년 전) · 범위(20년 이상)는 연도가 아니다.
_TWO_DIGIT = re.compile(rf"(?<!\d)'?(\d{{2}})년(?!\s*(?:{_AGO}|간|동안|째|차|이상|이하|미만|초과|마다|만에|넘|가량|정도))")

def relative_years(source: str, today: date) -> set[int]:
    """source의 상대 시점 말 · 두 자리 연도가 가리키는 연도. 재작성 문장에 새로 나와도 되는 연도는 이것뿐이다."""
    if _COMPARED.search(source):
        return set()
    out = {today.year + shift for pattern, shift in _FIXED if pattern.search(source)}
    out |= {today.year - int(n) for n in _YEARS_AGO.findall(source)}
    for yy in _TWO_DIGIT.findall(source):
        out.add((2000 if int(yy) <= today.year % 100 else 1900) + int(yy))
    return out


def _anchored(source: str, previous: str | None, parse: Callable[[str], ParsedQuery], today: date) -> set[int]:
    """직전 질문 연도 기준 말("전년", "그 3년 뒤")이 가리키는 연도(T3-114). 이어 묻는 턴만, 계산은 context.absolute_year."""
    if not previous:
        return set()
    resolved = absolute_year(source, parse(previous), today)
    return set(map(int, YEAR.findall(resolved))) - set(map(int, YEAR.findall(source))) if resolved else set()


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
    return set(_SHIFTED.findall(source)) | set(_TWO_DIGIT.findall(source))


def broken(text: str, source: str, *, parse: Callable[[str], ParsedQuery], today: date,
           previous: str | None = None, years=None) -> str | None:
    """재작성 문장 text가 원문 source의 조건을 지키지 못한 이유(코드 이름). 지켰으면 None.

    years = 재작성이 밝힌 새 연도의 근거(react.YearBasis 목록). 근거가 확인된 연도는 새로 나와도 되고, 그 근거 말의 숫자("2년 뒤"의 2)는 사라져도 된다(grounded).

    previous = 직전 질문(멀티턴). 이어 묻는 말은 직전 질문의 연도 · 숫자 · 지역을 가져올 수 있으므로 "새로 나와도 되는 것"에
    직전 질문의 것을 더한다. "빠지면 안 되는 것"은 이번 질문(source)의 것만 본다(이번 질문이 직전 조건을 바꿀 수 있다).

    - form     : 비었거나 여러 줄이거나 원문보다 지나치게 길다
    - year     : 명시 연도가 빠졌거나, 상대 시점 말로 설명되지 않는 연도가 새로 생겼다
    - number   : 원문 숫자가 빠졌거나 새 숫자가 생겼다(연도 계산으로 설명되는 것은 제외)
    - region   : 인식된 시도 집합이 달라졌다
    form만 문장을 버리는 이유이고, 나머지는 기록만 한다(T3-113).
    """
    text = text.strip()
    before = previous or ""
    if not text or "\n" in text or len(text) > 2 * (len(source) + len(before)) + 10:
        return "form"
    allowed = relative_years(source, today) | relative_years(before, today) | set(map(int, YEAR.findall(before)))
    allowed |= _anchored(source, previous, parse, today)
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
    return None


MAX_PARTS = 3  # 실전 1이 한 번에 읽는 표 수 상한과 같다 (retrieval/search.py MAX_TOGETHER)


def part_broken(text: str, source: str, *, parse: Callable[[str], ParsedQuery], today: date,
                previous: str | None = None, years=None) -> str | None:
    """지표별 검색 문장 text가 원문 source에 없는 조건을 만들어 냈는가(이유 코드). 괜찮으면 None.

    지표별 문장은 원문의 일부만 담으므로 "빠지면 안 된다"는 검사는 하지 않고 "새로 생기면 안 된다"만 본다
    (broken의 form · year · number · region 가운데 추가 쪽). 후보를 찾는 데만 쓰이고, 표를 고르는 2차 리랭커는 검색 문장
    (search_query가 있으면 그 문장)을, 계산(실전 1)은 이월 해석 문장을 본다."""
    text = text.strip()
    before = previous or ""
    if not text or "\n" in text or len(text) > len(source) + len(before) + 10:
        return "form"
    allowed = relative_years(source, today) | relative_years(before, today) | set(map(int, YEAR.findall(before)))
    allowed |= _anchored(source, previous, parse, today)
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


DROPPED = ("form", "count")  # T3-113: 문장 자체가 망가진 경우만 버린다. 나머지 이유는 기록만 한다


def checked_parts(parts: list[str] | None, source: str, **check) -> tuple[list[str] | None, str | None]:
    """(지표별 검색 문장 2~3개 | None, 걸린 이유 | None). 개수가 2~3이 아니거나 한 문장이라도 form이면 전부 버린다(일부만 쓰면
    한 지표로 쏠린다). year · number · region에 걸리면 문장은 쓰고 첫 이유를 기록한다(T3-113)."""
    if not parts:
        return None, None
    kept = list(dict.fromkeys(p.strip() for p in parts))
    if not 2 <= len(kept) <= MAX_PARTS:
        return None, "count"
    reasons = [why for part in kept if (why := part_broken(part, source, **check))]
    if "form" in reasons:
        return None, "form"
    return kept, (reasons[0] if reasons else None)


def _checked(text: str | None, source: str, **check) -> tuple[str | None, str | None]:
    """(대체할 문장 | None, 걸린 이유 | None). None · 원문과 같은 문장은 대체하지 않는다. form이면 버리고(None, "form"),
    다른 이유는 문장을 쓰고 이유만 돌려준다(T3-113)."""
    if text is None or text.strip() == source.strip():
        return None, None
    why = broken(text, source, **check)
    return (None, why) if why in DROPPED else (text.strip(), why)


def rewrite_queries(question: str, *, judge: Judge | None, parse: Callable[[str], ParsedQuery],
                    today: date | None = None, previous: str | None = None, parts: bool = False) -> dict:
    """검색용 문장을 만들고 검사한다. 판단 LLM이 없거나 실패하면 None(검색이 원문을 쓴다).

    previous = 직전 질문(멀티턴에서 이어 묻는 말을 혼자 뜻이 통하는 문장으로 쓰는 데 쓴다). 새 대화면 None.

    Out: search_query = 대체할 문장 또는 None, search_flagged = 검사에 걸린 이유 또는 None("form"이면 문장을 버렸다),
         by = "llm" | "none", thought = LLM의 메모. parts=True면 search_parts · parts_flagged("form" · "count"면 버렸다).
    """
    today = today or date.today()
    # T3-73 parts=True: 지표별 검색 문장(search_parts · parts_flagged)을 결과에 더한다
    more = {"search_parts": None, "parts_flagged": None} if parts else {}
    if parts:
        got = safe(lambda: judge.rewrite_queries(question, today, previous, parts=True)) if judge else None
    else:
        got = safe(lambda: judge.rewrite_queries(question, today, previous)) if judge else None
    if got is None:
        return {"search_query": None, "search_flagged": None, "by": "none", "thought": "", **more}
    years = getattr(got, "years", None)
    if parts:
        kept, why = checked_parts(getattr(got, "search_parts", None), question, parse=parse, today=today,
                                  previous=previous, years=years)
        more = {"search_parts": kept, "parts_flagged": why}
    search, search_why = _checked(got.search_query, question, parse=parse, today=today, previous=previous, years=years)
    return {"search_query": search, "search_flagged": search_why, "by": "llm", "thought": got.thought, **more}
