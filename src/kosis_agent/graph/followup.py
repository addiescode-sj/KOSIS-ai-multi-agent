"""이어 묻기 해석 앞의 후속 질문 규칙 (T3-60, 11/25 서버 점검): 기존 해석 규칙(read_turn)이 놓치는 세 경우를 코드로 정한다.
understand 노드가 read_turn 전에 본다(graph/main_graph.py).

1. 지표만 바꾼 짧은 질문("이혼은?"): 기존 규칙 4는 지표 낱말이 있으면 새 질문으로 보고 원문으로 검색해서, 직전 질문의
   연도·시도를 잃었다. 직전 질문이 연도·시도를 말했으면 그 조건을 앞에 붙인 독립 질문("2024년 이혼은?")으로 새로 찾는다.
   표는 바뀌므로 직전 표를 쓰지 않는다.
2. 시도를 더해 비교("부산이랑 비교해줘"): 기존 규칙 5는 시도를 바꿔 끼워서 부산 값만 답했다. 직전 시도 옆에 새 시도를
   더한 문장("2024년 서울과 부산 출생아 수 비교해줘")으로 직전 표에 묻는다.
3. 직전 표에 없는 시도(region_gap): 이월로 다시 쓴 질문이 직전 표에 없는 시도를 물으면("2024년 출생아 수"의 전국 표 +
   "서울은?") 직전 표를 쓰지 않고 다시 쓴 질문으로 새로 찾는다. 실전 1은 시도 칸이 없는 표에서 전국 값을 그대로 읽어
   거절하지 않기 때문이다. 찾은 표에도 없으면 검색·실전 1이 거절한다.

1·2는 규칙만이고 LLM을 부르지 않는다. 판단하지 못하면 None을 돌려 기존 read_turn이 정한다.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from kosis_agent.graph.context import NEW_QUESTION_CHARS, REGION_ALIASES, Reading, leftover, single_year
from kosis_rag.parse.schemas import ParsedQuery
from kosis_rag.shared.vocab import SIDO

RegionsOf = Callable[[str], "set[str] | None"]  # 표 키 -> 표가 가진 시도 이름 (시도 칸이 없으면 None)

# 기간을 따로 말하는 질문은 직전 연도를 붙이지 않는다("이혼 추이는?")
OWN_PERIOD = re.compile(r"추이|변화|동안|부터|까지|최근|역대|매년|해마다|연도별|년별")
COMPARE = re.compile(r"비교|대비|견주")
# "부산이랑", "부산하고", "부산과": 시도 바로 뒤의 함께 묶는 말
WITH = r"\s*(?:이랑|랑|하고|과|와|도\s*같이|도\s*함께)(?![가-힣])"
REQUEST_END = re.compile(r"\s*(?:(?:을|를)\s*)?(?:알려\s*(?:줘|주세요|줄래)|보여\s*(?:줘|주세요)|(?:은|는|이|가)(?:\s*(?:얼마|몇)\s*[가-힣]*|(?=\s*[?.!])))?\s*[?.!]*\s*$")


def _with_particle(word: str) -> str:
    """받침이 있으면 "과", 없으면 "와"."""
    last = word[-1]
    if "가" <= last <= "힣":
        return word + ("과" if (ord(last) - 0xAC00) % 28 else "와")
    return word + "과"


def _surface(text: str, region: str) -> str | None:
    """문장 안에서 그 시도를 쓴 표현(공식 이름 또는 줄임말), 없으면 None."""
    for alias in REGION_ALIASES:
        if (alias == region or alias in SIDO.get(region, [])) and alias in text:
            return alias
    return None


def carry_conditions(question: str, previous: str, parse: Callable[[str], ParsedQuery]) -> str | None:
    """지표만 바꾼 짧은 질문에 직전 질문의 연도·시도를 붙인 독립 질문. 붙일 것이 없거나 해당하지 않으면 None.

    예: "2024년 출생아 수 알려줘" + "이혼은?" → "2024년 이혼은?"
        "2023년 부산 혼인 건수는?" + "사망자 수는?" → "2023년 부산광역시 사망자 수는?"
    """
    cur = parse(question)
    if not cur.measures or cur.regions or cur.period_start or cur.period_end or cur.recent or OWN_PERIOD.search(question):
        return None
    if len(leftover(question)) >= 2 * NEW_QUESTION_CHARS:  # 긴 문장은 스스로 선 새 질문
        return None
    prev = parse(previous)
    if set(cur.measures) <= set(prev.measures):  # 같은 지표면 기존 규칙에 맡긴다
        return None
    parts = []
    if year := single_year(prev):
        parts.append(f"{year}년")
    if len(prev.regions) == 1:
        parts.append(prev.regions[0])
    if not parts:
        return None
    return " ".join([*parts, question.strip()])


def compare_regions(question: str, previous: str, parse: Callable[[str], ParsedQuery]) -> str | None:
    """직전 시도에 새 시도를 더해 비교하는 독립 질문. 해당하지 않으면 None.

    예: "2024년 서울 출생아 수 알려줘" + "부산이랑 비교해줘" → "2024년 서울과 부산광역시 출생아 수 비교해줘"
    """
    cur = parse(question)
    if len(cur.regions) != 1 or cur.measures:
        return None
    new = cur.regions[0]
    said = _surface(question, new) or new
    joined = re.search(re.escape(said) + WITH, question)
    if not COMPARE.search(question) and not joined:
        return None
    if len(leftover(COMPARE.sub(" ", question))) >= NEW_QUESTION_CHARS:
        return None
    prev = parse(previous)
    if len(prev.regions) != 1 or prev.regions[0] == new:
        return None
    old = _surface(previous, prev.regions[0])
    if old is None:
        return None
    text = previous.replace(old, f"{_with_particle(old)} {new}", 1)
    return REQUEST_END.sub("", text).rstrip() + " 비교해줘"


def follow_up(question: str, previous: str | None, parse: Callable[[str], ParsedQuery]) -> Reading | None:
    """규칙 1·2. 직전 질문이 없거나 해당하지 않으면 None(기존 read_turn이 정함)."""
    if not previous:
        return None
    if text := compare_regions(question, previous, parse):
        return Reading(use_previous_table=True, resolved_question=text, by="rule")
    if text := carry_conditions(question, previous, parse):
        return Reading(use_previous_table=False, resolved_question=text, by="rule")
    return None


# ---------------------------------------------------------------- 직전 답의 시도 (T3-110 R3)
# "가장 많은 곳은?" → 경기도, 다음 턴 "거기 이혼 건수는?": 27B 해석기는 직전 *질문*만 보므로 "거기"가 경기도인지 모른다
# (QA55 M2-3: 전국 혼인·이혼을 나열). 직전 답의 핵심 값(parquet 셀의 라벨)이 시도 하나를 가리키면 "거기"를 그 시도로 바꾼다.
PLACE_REF = re.compile(r"(?<![가-힣])(거기|그곳|그\s*지역|그\s*시도|그\s*도시)(?:에서|서|의|는|은|도|만|가|이)?(?![가-힣])")


def answer_place(facts: list[dict], key_fact_id: str | None, cited: list[str] | None = None) -> str | None:
    """직전 답이 가리킨 시도(공식 이름) 하나. 핵심 값이 있으면 그 값의 시도, 없으면 답 문장이 인용한 값(cited, 없으면
    모든 값)이 모두 같은 시도일 때 그 시도. "가장 많은 곳은?" 답은 17개 시도를 읽어도 문장은 1위만 인용한다 (M2-3).
    시도가 둘 이상이거나 전국이면 None(가리킬 곳이 하나가 아님: 17개 시도 나열 뒤의 "거기"는 정하지 않는다)."""
    def places(fact: dict) -> set[str]:
        return {v for v in (fact.get("dims") or {}).values() if v in SIDO}

    key = next((f for f in facts if f.get("id") == key_fact_id), None)
    pool = [f for f in facts if f.get("id") in set(cited)] if cited else facts
    # T3-132: 핵심 값이 계산 값(차이·배수, dims 없음)이면 인용한 값들의 시도를 본다
    key = key if key is not None and key.get("dims") else None
    found = places(key) if key is not None else set().union(*(places(f) for f in pool)) if pool else set()
    return next(iter(found)) if len(found) == 1 else None


def fill_place(question: str, place: str | None, parse: Callable[[str], ParsedQuery]) -> str | None:
    """"거기 이혼 건수는?" + 경기도 → "경기도 이혼 건수는?". 바꿀 것이 없으면(가리키는 말·직전 시도 없음, 이미 시도를 말함) None."""
    if not place or parse(question).regions or not PLACE_REF.search(question):
        return None
    return PLACE_REF.sub(place, question, count=1)


def unclear_place(question: str, place: str | None, parse: Callable[[str], ParsedQuery]) -> bool:
    """"거기·그곳·그 지역"이 있는데 시도를 말하지 않았고 직전 답이 가리킨 시도도 하나가 아니다(17곳 나열, 1·2위를 함께 인용,
    전국, 직전 답 없음). 어느 곳인지 추측하면 직전 표·전국으로 엉뚱한 값을 답하므로(T3-110 측정 P11·P04) 되묻는다."""
    return place is None and PLACE_REF.search(question) is not None and not parse(question).regions


def place_follow(placed: str, previous: str | None, parse: Callable[[str], ParsedQuery]) -> tuple[str, bool]:
    """시도로 바꾼 문장에 직전 연도를 붙이고(기간을 말하지 않았을 때), 지표가 직전 질문과 다른지 알려 준다.
    지표가 다르면 직전 표를 다시 쓰면 안 된다 (QA55 M2-3: 혼인 표로 "경기도 이혼 건수"를 답함).

    예: "경기도 이혼 건수는?" + 직전 "2023년 시도별 혼인 건수 중 가장 많은 곳은?" → ("2023년 경기도 이혼 건수는?", True)"""
    cur, prev = parse(placed), parse(previous or "")
    if not (cur.period_start or cur.period_end or cur.recent or OWN_PERIOD.search(placed)) and (year := single_year(prev)):
        placed = f"{year}년 {placed}"
    # PR #120 리뷰: 지표 사전에 없는 낱말("거기 고용률은?")도 지표가 바뀐 것으로 본다. 같은 지표로 확인될 때만(사전 지표가
    # 직전 질문 안에 있음, 또는 시도·연도·조사 말고 남는 말이 없음: "거기는?") 직전 표를 다시 쓴다
    same = set(cur.measures) <= set(prev.measures) if cur.measures else not leftover(placed)
    return placed, not same


# 직전 대화가 없는데 앞 내용을 가리키는 말만 있는 질문("작년 거랑 비교해줘", "그거 얼마야?")은 무엇을 찾는지 알 수 없다 (T3-110 R4)
# 시점 낱말(그때·아까·방금)은 "방금 발표된 고용률"처럼 새 질문에도 쓰여 넣지 않는다 (PR #120 리뷰)
DANGLING = re.compile(r"(?<![가-힣])(그거|이거|저거|그것|이것|거기|거(?=랑|와|하고|보다|에\s*비해|\s*대비))")
# 가리키는 말 말고 남아도 무엇을 찾는지 알 수 없는 말: 상대 연도·비교·요청 표현
_ASK_ONLY = re.compile(r"재작년|작년|올해|전년|비교|얼마|어때|어떻|알려|보여|해\s*줘|줘|야|돼|랑|와|하고|보다|대비|에\s*비해")


def dangling_reference(question: str, parse: Callable[[str], ParsedQuery]) -> bool:
    """지표 없이 앞 내용을 가리키는 말만 있는가. 직전 질문이 없을 때만 부른다(있으면 이어 묻기 해석이 정함).
    지표 사전에 없는 낱말이 남으면("그거 고용률이랑 비교해줘") 27B의 검색 판단을 따른다."""
    if parse(question).measures or not DANGLING.search(question):
        return False
    return len(leftover(_ASK_ONLY.sub(" ", DANGLING.sub(" ", question)))) < 2


def region_gap(resolved: str, table_key: str | None, parse: Callable[[str], ParsedQuery],
               regions_of: RegionsOf | None) -> bool:
    """규칙 3: 다시 쓴 질문이 묻는 시도 중 직전 표에 없는 것이 있는가. 표 정보를 모르면 False(기존 동작)."""
    if regions_of is None or not table_key:
        return False
    asked = set(parse(resolved).regions) - {"전국"}
    if not asked:
        return False
    try:
        held = regions_of(table_key)
    except KeyError:
        return False
    return held is None or not asked <= held


def sub_table(question: str, subs: list[dict], parse: Callable[[str], ParsedQuery],
              regions_of: RegionsOf | None) -> str | None:
    """T3-123: 이어 묻기 문장(27B가 쓴 독립 문장 또는 그것을 나눈 하위 질문)이 직전 multi의 하위 질문 하나를 잇는가.
    이으면 그 하위 질문의 표 키, 아니면 None(새로 검색).

    대상은 27B가 문장에 남긴 지표로 정해지고, 코드는 실전 2 파서 지표로 맞춘다(LLM 출력 스키마는 바꾸지 않음):
    - 문장의 파서 지표가 있고, 그 지표를 모두 품은 하위 질문이 딱 하나여야 한다(둘 이상·없음이면 고르지 않음)
    - 그 표에 문장이 묻는 시도가 있어야 한다(region_gap, 직전 표 재사용과 같은 검사)
    ponytail: 파서가 모르는 지표("관광객")는 고르지 못하고 검색으로 간다(T3-101 B 경로). 27B 대상 선택은 그 몫이 클 때."""
    asked = set(parse(question).measures)
    if not asked:
        return None
    hits = [s["table_key"] for s in subs if s.get("table_key") and asked <= set(parse(s["question"]).measures)]
    if len(hits) != 1:
        return None
    return None if region_gap(question, hits[0], parse, regions_of) else hits[0]
