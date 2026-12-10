"""Context Resolver: 이번 질문을 직전 대화에 비춰 어떻게 실행할지 정한다 (T3-23 지시어 규칙 + T3-27 이월·차트).

정하는 것은 네 가지다(Reading):
- use_previous_table : 검색 없이 직전 턴의 표(active_table)를 다시 쓸지
- resolved_question  : 실전 1에 넘길 문장 (이월이면 직전 질문에 이번 조건을 채운 독립 질문, 아니면 원문)
- chart_type         : 요청한 차트 종류 (bar | line | pie | stacked, 종류 말이 없으면 None)
- chart_only         : 숫자는 그대로 두고 차트만 다시 그려 달라는 요청인지

해석 방식 (plans/T3-27.md 옵션 B, `mode`로 바꿈):
- rules  : 아래 규칙만. 판단하지 못하면 원문으로 새 검색(PR #9 동작)
- hybrid : 규칙 먼저, 규칙이 판단하지 못한 턴만 LLM 한 번 (기본)
- llm    : 직전 표가 있으면 매 턴 LLM 한 번 (규칙은 지시어·차트 판단에도 쓰지 않음)

규칙 (LLM 0):
1. 직전 표가 없으면 새 질문이다.
2. 차트 말("막대그래프", "꺾은선", "차트로 그려")이 있고 지표 낱말·시도·연도·분류가 없으면 차트만 다시 그린다
   ("선으로 그려줄 수 있어?"처럼 차트를 부탁하는 말투가 붙어도 된다).
3. "그 표", "이 통계" 같은 지시어가 있으면 직전 표에 이번 질문을 그대로 묻는다(PR #9 규칙).
4. 조건 표현(연도·시도·정정어·조사·지시어·차트어)을 지우고도 내용 낱말이 6자 이상 남거나, 실전 2가 지표 낱말을
   읽으면 새 질문이다. 골든 90문항 중 13개는 지표 낱말이 없어서("태어난 아이" 등), 지표 낱말만으로는 새 질문을
   가를 수 없다. 그래서 "남는 내용"을 같이 본다.
5. 남는 내용이 6자보다 짧고 시도·연도·정정어가 있으면 이월이다("부산은?", "아니 2023년으로", "울산 쪽 숫자도 알려줘").
   직전 질문 문장에서 바뀐
   표현(시도 이름, "YYYY년")을 새 값으로 바꿔 끼운 문장을 만든다. 바꿀 표현을 직전 문장에서 못 찾거나 기간이
   범위면 판단하지 않는다(틀린 문장을 만들지 않음).
   상대 연도는 코드가 계산해 "YYYY년"으로 바꾼 뒤 같은 이월을 한다(absolute_year, T3-114): "작년·올해·N년 전"은
   오늘(STAT_TODAY) 기준, "전년·이듬해·그 N년 뒤·같은 해"는 직전 질문 연도 기준. LLM이 계산한 연도는 verify_reading이 막으므로 규칙이 맡는다.
6. 그 밖("남자는?")은 판단하지 않는다 → hybrid면 LLM, rules면 원문으로 새 검색.

LLM 결과는 코드가 검사한다(verify_reading): 독립 질문의 시도·분류·지표 낱말과 숫자가 직전 질문 또는 이번 질문에
있는 것이어야 한다. 하나라도 벗어나면 그 해석을 버린다(LLM이 지어낸 조건이 실전 1에 들어가지 않게).
표 키는 어떤 경우에도 LLM이 고르지 않는다(active_table 또는 새 검색 결과).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from kosis_rag.parse.schemas import ParsedQuery
from kosis_rag.shared.vocab import SIDO

ChartType = Literal["bar", "line", "pie", "stacked"]
Mode = Literal["rules", "hybrid", "llm"]

# ---------------------------------------------------------------- 지시어 (T3-23)
# 지시어(그·이·저·같은·위·방금·아까·앞) + 표를 뜻하는 말. 뒤에는 조사·공백·문장 끝·문장부호만 온다.
# - (?<![가-힣]) : 지시어 앞이 한글이면 다른 낱말의 일부다 (예: "높이 표로" 의 "이").
# - (?=...)     : "표" 뒤가 "준·본·시" 같은 글자면 "표준·표본·표시" 같은 다른 낱말이다 (예: "이 표준인구").
REFERENCE = re.compile(
    r"(?<![가-힣])(그|이|저|같은|위|방금|아까|앞)\s*(?:의\s*)?(통계표|표|통계|자료)"
    r"(?=$|\s|[.,?!]|에서|에|으로|로|를|을|은|는|이|가|의|도|만|와|과|랑|하고)"
    r"|(?<![가-힣])(거기서|여기서|거기|여기)(?=$|\s|[.,?!]|에서|는|도|만)"
)


def refers_to_previous_table(question: str) -> bool:
    """질문이 직전 턴의 표를 가리키면 True."""
    return REFERENCE.search(question) is not None


# ---------------------------------------------------------------- 차트 요청 (T3-27)
CHART_WORDS = re.compile(r"그래프|차트|시각화|그려|막대|꺾은선|선\s*그래프|원형|파이|도표")
CHART_KINDS: list[tuple[re.Pattern, ChartType]] = [  # 먼저 맞는 것이 이긴다 ("누적 막대"는 누적. "누적 확진자"는 차트 말이 아님)
    (re.compile(r"누적\s*(막대|바|그래프|차트)"), "stacked"),
    (re.compile(r"막대|바\s*차트|바\s*그래프"), "bar"),
    (re.compile(r"꺾은선|선\s*그래프|라인|(?<![가-힣])선(?=으로|\s*차트)"), "line"),
    (re.compile(r"원형|파이"), "pie"),
]


def chart_request(question: str) -> tuple[bool, ChartType | None]:
    """(차트를 요청했는가, 요청한 종류). 종류 말 없이 "그래프로 보여줘"면 (True, None) = 실전 1이 고른 종류."""
    if not CHART_WORDS.search(question):
        return False, None
    return True, next((kind for pattern, kind in CHART_KINDS if pattern.search(question)), None)


# ---------------------------------------------------------------- 이월 판단 (T3-27)
REGION_ALIASES = sorted({alias for name, aliases in SIDO.items() for alias in (name, *aliases)} | {"전국"},
                        key=len, reverse=True)
YEAR = re.compile(r"(\d{4})\s*년(?:도)?")
FOLLOW_ON = re.compile(r"\s*(그럼|그러면|그렇다면|그리고|그건|그거는|그때)(?![가-힣])")  # 직전 질문을 잇는 문두 접속어
CORRECTION = re.compile(r"(?<![가-힣])(아니|아니고|말고|대신|다시|기준으로|기준)(?![가-힣])")
# 지운 뒤 "남는 내용"을 셀 때 빼는 말 (내용 낱말이 아님)
# - FILLER_WORDS: 맞장구·요청 표현. 어디에 있든 지운다.
# - PARTICLES  : 한 글자 조사·어미. 낱말 끝에서만 지운다("자연증가건수"의 "가"처럼 낱말 안의 글자는 남긴다).
FILLER_WORDS = re.compile(
    r"어때요|어때|어떤가요|어떤가|어떻게\s*돼|그럼|그러면|그리고|이걸|이거|그걸|그거|저거|"
    r"해줘|해주세요|알려줘|알려주세요|보여줘|보여주세요|줘|주세요|좀|\d{1,2}\s*월|[?!.,~]"
)
PARTICLES = re.compile(r"(은요|는요|이요|도요|으로|쪽은|쪽|로|은|는|요|이|가|의|에|도|만|값)(?=\s|$)")
# 조건 표현을 지우고도 한글 내용이 이만큼 남으면 새 질문. 시도·연도가 있고 지표 낱말이 없는 골든 문항 중 남는 내용이
# 가장 짧은 것이 8자("2025년 기대수명은 몇 년이야?" → "기대수명몇년이야")라서, 6자부터 새 질문으로 본다.
# 그보다 짧은 "어떻게 나와", "숫자도 알려줘", "수치로 다시" 같은 말투는 시도·연도가 있으면 이월로 본다(규칙 5).
NEW_QUESTION_CHARS = 6


def leftover(question: str) -> str:
    """조건 표현(시도·연도·정정어·지시어·차트어·조사·요청 표현)을 지우고 남는 한글 내용."""
    text = REFERENCE.sub(" ", question)
    text = YEAR.sub(" ", text)
    text = re.sub(r"\d+", " ", text)
    for alias in REGION_ALIASES:
        text = text.replace(alias, " ")
    text = CHART_WORDS.sub(" ", text)
    text = CORRECTION.sub(" ", text)
    text = FILLER_WORDS.sub(" ", text)
    for _ in range(2):  # "부산 쪽은" 처럼 조사가 두 겹이면 두 번 벗긴다
        text = PARTICLES.sub(" ", text)
    return "".join(re.findall(r"[가-힣A-Za-z]+", text))


def single_year(parsed: ParsedQuery) -> str | None:
    """질문이 연도 하나를 말하면 그 연도("YYYY"), 범위·여러 해·월이면 None."""
    if parsed.period_start and parsed.period_start == parsed.period_end and len(parsed.period_start) == 4:
        return parsed.period_start
    return None


# T3-114: 상대 연도는 두 묶음이다(한국어 쓰임 그대로).
# - 오늘 기준(말하는 때): 올해 · 금년 · 작년 · 지난해 · 재작년 · 내년 · "N년 전"("그" 없이). 이어 묻기여도 오늘 기준이다.
# - 앞 시점 기준(직전 질문 연도): 전년 · 전년도 · 그 전해 · 이듬해 · 다음 해 · "그 N년 전/뒤" · "N년 뒤/후" · 같은 해 · 그해.
# 비교 기준으로 쓰인 말("작년 대비", "작년에 비해", "작년과 비교", "전년보다")은 연도로 바꾸지 않는다(COMPARED_AFTER, queries도 같은 목록).
COMPARED_AFTER = r"\s*(?:대비|보다|에\s*비해|[과와]\s*비교)"
NOT_COMPARISON = rf"(?!{COMPARED_AFTER})"
# 연도(2070년) 끝자리를 햇수로 읽지 않게 숫자 앞은 숫자가 아니어야 하고, 전국 · 전체 · 후반 · 후기 같은 낱말은 제외한다
AGO = r"전(?!국|체|부|반|후|년|월|세|기)"
AFTER = r"(?:뒤|후(?!반|기|년|월))"
# (패턴, 햇수, 기준) — 먼저 맞는 것이 이긴다: "재작년"이 "작년"보다, "그 3년 전"이 "3년 전"보다 앞
RELATIVE_YEAR: list[tuple[re.Pattern, int, str]] = [
    (re.compile(r"그\s*(?P<n>\d{1,2})\s*년\s*(?:" + AGO + "|앞)" + NOT_COMPARISON), -1, "previous"),
    (re.compile(r"그\s*(?P<n>\d{1,2})\s*년\s*" + AFTER + NOT_COMPARISON), 1, "previous"),
    (re.compile(r"(?<!\d)(?P<n>\d{1,2})\s*년\s*" + AFTER + NOT_COMPARISON), 1, "previous"),
    (re.compile(r"재작년" + NOT_COMPARISON), -2, "today"),
    (re.compile(r"(?<!\d)(?<!그)(?<!그\s)(?P<n>\d{1,2})\s*년\s*(?:" + AGO + "|앞)" + NOT_COMPARISON), -1, "today"),
    (re.compile(r"(?:작년|지난\s*해)" + NOT_COMPARISON), -1, "today"),
    (re.compile(r"(?:올해|금년)" + NOT_COMPARISON), 0, "today"),
    (re.compile(r"내년" + NOT_COMPARISON), 1, "today"),
    # "전해"만으로는 읽지 않는다("전해 주세요"). "그 전해 · 직전 해"만
    (re.compile(r"(?:전년(?:도)?|(?:그\s*|직)\s*전\s*해|한\s*해\s*전)" + NOT_COMPARISON), -1, "previous"),
    (re.compile(r"(?:익년|이듬해|(?:그\s*)?다음\s*해|한\s*해\s*(?:뒤|후))" + NOT_COMPARISON), 1, "previous"),
    # T3-95: "같은 해 · 그해 · 같은 기간" = 직전 질문의 연도 그대로 (직전 시점이 하나일 때만)
    (re.compile(r"(?:같은\s*(?:해|기간|연도|년도)|그\s*해|동기간)(?![가-힣])"), 0, "previous"),
]


def absolute_year(question: str, prev: ParsedQuery | None, today: date | None = None) -> str | None:
    """상대 연도를 "YYYY년"으로 바꾼 질문(T3-114). 상대 연도 말이 없거나 기준 연도가 없으면 None.

    오늘 기준 말은 today(STAT_TODAY)의 연도에서, 앞 시점 기준 말은 직전 질문 연도(시점이 하나일 때)에서 센다.
    today가 없으면(STAT_TODAY 비움) 오늘 기준 말은 바꾸지 않는다: 실전 1이 그 말을 표의 최신 시점으로 읽는 것과 같게
    (첫 턴과 이어 묻기가 같은 뜻이 되게, 12/7 리뷰).
    예: 직전 "2020년 …" + "작년은?" → "2025년은?"(오늘 2026), "전년은?" → "2019년은?", "그 3년 뒤는?" → "2023년은?"
        직전 "2025년 3월 …"(시점 202503)도 연도 2025 기준이다. 월은 carry_over가 직전 문장에 그대로 남긴다.
    """
    base_prev = (prev.period_start[:4] if prev is not None and prev.period_start
                 and prev.period_start == prev.period_end else None)
    for pattern, step, basis in RELATIVE_YEAR:
        if m := pattern.search(question):
            base = (today.year if today is not None else None) if basis == "today" else base_prev
            if base is None:
                return None
            year = int(base) + step * int(m.groupdict().get("n") or 1)
            return f"{question[:m.start()]}{year}년{question[m.end():]}"
    return None


def carry_over(previous: str, prev: ParsedQuery, current: ParsedQuery) -> str | None:
    """직전 질문 문장에 이번 질문의 시도·연도를 바꿔 끼운 독립 질문. 바꿀 수 없으면 None(판단하지 않음).

    예: "2025년 경기도에서 태어난 아이는 몇 명이에요?" + "부산은?" → "2025년 부산광역시에서 태어난 아이는 몇 명이에요?"
        "2025년 경기도에서 태어난 아이는 몇 명이에요?" + "아니 2023년으로" → "2023년 경기도에서 태어난 아이는 몇 명이에요?"
    """
    text, changed = previous, False
    if current.regions:
        names = {*prev.regions, "전국"}
        surfaces = [a for a in REGION_ALIASES if any(a == n or a in SIDO.get(n, []) for n in names) and a in text]
        if not surfaces:
            return None
        # T3-95: "서울과 부산은?"처럼 시도가 둘 이상이면 직전 시도 자리에 모두 넣는다
        text = text.replace(surfaces[0], ", ".join(current.regions), 1)
        changed = True
    year = single_year(current)
    if year:
        old = single_year(prev) or (prev.period_start if prev.period_start and prev.period_start == prev.period_end
                                    else None)
        if old is None or YEAR.search(text) is None:
            return None  # 직전 질문이 기간 범위이거나 연도가 없으면 바꾸지 않는다
        text = re.sub(rf"{old[:4]}(\s*년)", rf"{year}\1", text)
        changed = True
    return text if changed and text != previous else None


# ---------------------------------------------------------------- 해석 결과와 검증
class Reading(BaseModel):
    """이번 턴을 어떻게 실행할지. by = 누가 정했나 (rule | llm | none: 직전 표 없음·판단 보류 후 원문)."""

    use_previous_table: bool = False
    resolved_question: str
    chart_type: ChartType | None = None
    chart_only: bool = False
    by: Literal["rule", "llm", "none"] = "none"
    fault: str | None = None  # T3-131: LLM 문장이 검사(reading_fault)에서 떨어진 이유. 기록용, 판단에 쓰지 않음


class LLMReading(BaseModel):
    """LLM 해석기의 출력. HCX에 JSON 한 줄로 받아 이 모델로 검증한다(make_llm_reader)."""

    standalone_question: str = Field(description="이번 질문을 직전 질문의 조건으로 채워, 그것만 읽어도 뜻이 통하게 다시 쓴 질문. 이번 질문이 스스로 완결된 새 질문이면 이번 질문 그대로.")
    use_previous_table: bool = Field(description="직전 질문과 같은 지표를 묻고 지역·기간·분류(성별·연령 등)만 바꾸거나 더하면, 또는 '그 표'처럼 직전 표를 가리키거나 차트만 요청하면 true. 다른 지표를 물으면 false(조건만 이어받아도 false).")
    chart_type: ChartType | None = Field(default=None, description="차트를 요청했으면 bar, line, pie, stacked(누적 막대) 중 하나. 종류를 말하지 않았거나 차트 요청이 없으면 null.")
    chart_only: bool = Field(default=False, description="숫자는 그대로 두고 직전 답을 차트로만 다시 그려 달라는 요청이면 true.")


LLMReader = Callable[[str, str], LLMReading]  # (직전 질문, 이번 질문) -> LLMReading


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+", text))


TOKEN_ENDINGS = re.compile(r"(에서|에게|으로|이에요|예요|이야|인가요|인가|입니까|은|는|이|가|을|를|의|에|로|도|만|요)$")


JOINERS = {"와", "과", "및", "랑", "이랑", "하고"}


# T3-131: 이번 질문이 계산을 말할 때만, LLM 독립 질문이 그 계산을 다른 낱말로 써도 된다("%" → "퍼센트", "합치면" → "합계").
# 단서가 없는 질문("부산은?", "합계출산율은?", "취업 프로그램은?")에는 허용하지 않고(묻지 않은 계산 금지), 단서 종류별로
# 그 종류의 낱말만 허용한다(합을 물었는데 비율, 비율을 물었는데 합이 끼어들지 않게). 숫자·시도·지표 검사는 그대로다.
SUM_CUE = re.compile(r"(?<![종통결조연융적부복화규배접혼집])합(?:치|하|해|쳐|산|계(?!출산))|더하|더해|더한")
RATE_CUE = re.compile(r"%(?!p)|퍼센트(?!포인트)|(?:몇|\d)\s*프로(?![가-힣])|비율|비중|(?<!노후 )대비|차지")
_END = r"(?:이야|야|인가요|인가|인지|예요|이에요|은|는|이|가|을|를|의|도|로|으로|에서|과|와)?"
_COMMON = r"값|얼마"  # "합친 값은 얼마야"
SUM_TOKEN = re.compile(rf"^(?:합(?:이|은|을|과|이야|으로)?|(?:합계|합산|{_COMMON}){_END}|합(?:친|한|쳐서|해서|치면|하면))$")
RATE_TOKEN = re.compile(rf"^(?:(?:퍼센트|비율|비중|대비|{_COMMON}){_END}|차지(?:하는|한|해|하는지|하)?)$")


def _op_tokens(question: str) -> list[re.Pattern]:
    """이번 질문의 계산 단서 종류 → 독립 질문에서 넘길 계산 낱말 패턴들(없으면 빈 목록 = 지금 검사)."""
    return [token for cue, token in ((SUM_CUE, SUM_TOKEN), (RATE_CUE, RATE_TOKEN)) if cue.search(question)]


def _new_words(text: str, sources: str, ops: list[re.Pattern] | None = None) -> list[str]:
    """text의 한글 낱말 중 sources(직전 질문 + 이번 질문)에 없는 것. 낱말 끝 조사·어미는 떼고 비교한다.
    ops = T3-131 스위치가 켜졌을 때 넘길 계산 낱말 패턴들(_op_tokens, 단서가 없으면 빈 목록). 낱말 전체가 맞을 때만 넘긴다.
    켜졌으면 조사만 남은 낱말("전국에서"에서 시도 이름을 지운 뒤 남는 "에서")도 넘긴다. None = 꺼짐(지금 동작)."""
    out = []
    for token in re.findall(r"[가-힣]+", text):
        if token in JOINERS:  # "서울과 부산"의 접속 조사는 조건이 아니다 (T3-95: 시도 추가 비교를 LLM이 씀)
            continue
        if ops is not None and (TOKEN_ENDINGS.fullmatch(token) or any(pattern.match(token) for pattern in ops)):
            continue
        stem = TOKEN_ENDINGS.sub("", token) or token
        if stem not in sources and token not in sources:
            out.append(token)
    return out


def _borrowed(standalone: str, question: str) -> list[str]:
    """독립 질문의 한글 낱말 중 이번 질문에 없는 것(= 직전 질문에서 빌려 온 것). 시도 이름은 뺀다."""
    for alias in REGION_ALIASES:
        standalone = standalone.replace(alias, " ")
    return _new_words(standalone, question)


def verify_reading(reading: LLMReading, previous: str, question: str, parse: Callable[[str], ParsedQuery],
                   ops: bool = False) -> bool:
    """LLM 독립 질문이 직전·이번 질문만으로 만들어졌는가. 하나라도 어기면 False(그 해석은 버림).

    - 숫자: 직전·이번 질문에 있는 숫자만 (LLM이 만든 숫자 = 버그)
    - 시도: 실전 2 규칙으로 읽은 시도가 직전·이번 질문의 시도 안에 있어야 함 (지역을 지어내지 않음)
    - 낱말: 한글 낱말이 직전·이번 질문 어딘가에 있어야 함 (다른 지표·분류로 바꿔 말하지 않음).
      처음에는 실전 2가 읽은 지표·분류 낱말 집합을 비교했지만, "태어난 아이" → "출생아"처럼 같은 뜻을 바꿔 말해도
      걸리고 "남자는?"의 "남자"는 분류로 안 읽혀서, 낱말 자체를 비교하는 쪽으로 바꿨다(tests/test_workflow.py).
      ops(T3-131, AGENT_READING_OPS): 이번 질문에 계산 단서가 있으면 그 종류의 계산 낱말은 없어도 된다
      (합 단서 SUM_CUE → 합·합계·합산, 비율 단서 RATE_CUE → 퍼센트·비율·비중·대비·차지).
    - 지표: 이번 질문을 실전 2 파서가 지표로 읽었으면 해석 문장에도 그 지표가 있어야 함 (이번 질문의 지표를 직전 지표로
      바꿔 쓰지 않음, T3-101). 파서가 모르는 지표("관광객")는 이 검사로 못 막는다.
    """
    return reading_fault(reading, previous, question, parse, ops) is None


def reading_fault(reading: LLMReading, previous: str, question: str, parse: Callable[[str], ParsedQuery],
                  ops: bool = False) -> str | None:
    """verify_reading이 버리는 이유(T3-131 기록용). None = 통과. region · number · measure · word:<낱말,…>."""
    got, prev, cur = parse(reading.standalone_question), parse(previous), parse(question)
    if not set(got.regions) <= set(prev.regions) | set(cur.regions):
        return "region:" + ",".join(sorted(set(got.regions) - set(prev.regions) - set(cur.regions)))
    if not _numbers(reading.standalone_question) <= _numbers(previous) | _numbers(question):
        return "number:" + ",".join(sorted(_numbers(reading.standalone_question) - _numbers(previous) - _numbers(question)))
    if not set(cur.measures) <= set(got.measures):
        return "measure:" + ",".join(sorted(set(cur.measures) - set(got.measures)))
    # 시도 이름은 위에서 시도 단위로 검사했으므로 낱말 비교에서는 뺀다("부산" → "부산광역시"처럼 공식 이름으로 풀어 써도 됨)
    text = reading.standalone_question
    for alias in REGION_ALIASES:
        text = text.replace(alias, " ")
    words = _new_words(text, previous + " " + question, ops=_op_tokens(question) if ops else None)
    return "word:" + ",".join(words) if words else None


# HCX 프롬프트의 예시. 빌더 시나리오(evals/builders/multiturn.py)와 다른 표·표현으로 쓴다(시나리오를 외우지 않게).
# T3-95: 27B가 규칙 없이 매 턴 해석하므로, 규칙이 맡던 경우(지시어·차트만·시도 추가 비교·분류 이월·지표 변경)를 예시로 덮는다.
LLM_EXAMPLES = [
    ("2023년 서울 혼인 건수는?", "대구는?",
     {"standalone_question": "2023년 대구 혼인 건수는?", "use_previous_table": True, "chart_type": None, "chart_only": False}),
    ("2022년 전국 사망자 수 알려줘", "2019년 걸로 바꿔줘",
     {"standalone_question": "2019년 전국 사망자 수 알려줘", "use_previous_table": True, "chart_type": None, "chart_only": False}),
    ("2021년 광주 고용률 알려줘", "여자는?",
     {"standalone_question": "2021년 광주 여자 고용률 알려줘", "use_previous_table": True, "chart_type": None, "chart_only": False}),
    ("2021년 광주 고용률 알려줘", "대전이랑 비교하면?",
     {"standalone_question": "2021년 광주와 대전 고용률 비교해줘", "use_previous_table": True, "chart_type": None, "chart_only": False}),
    ("2020년 경북 65세 이상 인구는?", "그 표에서 80세 이상은?",
     {"standalone_question": "2020년 경북 80세 이상 인구는?", "use_previous_table": True, "chart_type": None, "chart_only": False}),
    ("2023년 서울 혼인 건수는?", "이혼 건수는?",
     {"standalone_question": "2023년 서울 이혼 건수는?", "use_previous_table": False, "chart_type": None, "chart_only": False}),
    ("2023년 서울 혼인 건수는?", "인천 외국인 주민 수는?",
     {"standalone_question": "인천 외국인 주민 수는?", "use_previous_table": False, "chart_type": None, "chart_only": False}),
    ("2015년부터 2020년까지 합계출산율 추이", "선 그래프로 그려줄래?",
     {"standalone_question": "2015년부터 2020년까지 합계출산율 추이", "use_previous_table": True, "chart_type": "line",
      "chart_only": True}),
    ("2022년 전국 출생아 수 알려줘", "그 표에서 합계출산율은?",
     {"standalone_question": "2022년 전국 합계출산율은?", "use_previous_table": True, "chart_type": None, "chart_only": False}),
    ("2015년부터 2020년까지 합계출산율 추이", "2018년 값만 숫자로 알려줘",
     {"standalone_question": "2018년 합계출산율 알려줘", "use_previous_table": True, "chart_type": None, "chart_only": False}),
    # T3-101: 직전 질문에 지표가 둘(multi)이면, 이번 질문이 지표를 말하지 않을 때 둘 다, 하나를 말하면 그 하나만 남긴다
    ("2022년 대전 출생아 수와 혼인 건수 알려줘", "2019년은?",
     {"standalone_question": "2019년 대전 출생아 수와 혼인 건수 알려줘", "use_previous_table": False, "chart_type": None,
      "chart_only": False}),
    ("2022년 대전 출생아 수와 혼인 건수 알려줘", "혼인 건수만 2019년으로",
     {"standalone_question": "2019년 대전 혼인 건수 알려줘", "use_previous_table": False, "chart_type": None,
      "chart_only": False}),
]


def parse_llm_reading(text: str) -> LLMReading:
    """HCX 응답 문장에서 첫 JSON 객체를 읽어 LLMReading으로 검증한다. JSON이 없으면 ValueError.

    실전 2 HCX 리랭커(kosis_rag.rerank.hcx.parse)와 같은 방식이다: 모델이 앞뒤에 말을 덧붙이거나 객체를 두 번 써도
    첫 객체만 쓴다.
    """
    start = text.find("{")
    if start < 0:
        raise ValueError(f"no JSON in reply: {text[:80]!r}")
    data, _ = json.JSONDecoder().raw_decode(text, start)
    return LLMReading.model_validate(data)


def make_llm_reader(chat_model) -> LLMReader:
    """LangChain chat model(예: langchain_naver.ChatClovaX) → LLMReader. 호출 1회, JSON 한 줄로 받아 코드가 검증한다.

    with_structured_output을 쓰지 않는 이유 (2026-11-09 HCX 실측, plans/T3-27.md Result):
    langchain-naver의 function_calling은 `parallel_tool_calls`, json_schema·json_mode는 `response_format`을 보내는데
    HCX-005·HCX-007 모두 400으로 거절했다. bind_tools는 HCX-005에서만 됐고 독립 질문을 다시 쓰지 않았다.
    """
    fields = "\n".join(f"- {name}: {f.description}" for name, f in LLMReading.model_fields.items())
    examples = "\n".join(f"직전 질문: {p}\n이번 질문: {q}\n답: {json.dumps(a, ensure_ascii=False)}"
                          for p, q, a in LLM_EXAMPLES)
    system = ("너는 국가통계(KOSIS) 챗봇의 대화 해석기다. 직전 질문과 이번 질문을 보고 이번 질문을 어떻게 실행할지 정한다.\n"
              "판단 순서:\n"
              "1. 차트만: 숫자·조건은 그대로 두고 직전 답을 그래프·차트로 다시 그려 달라는 말이면 chart_only=true, "
              "standalone_question은 직전 질문 그대로.\n"
              "2. 같은 표: '그 표', '같은 표', '거기서', '이 통계'처럼 직전 표를 가리키면 지표가 바뀌어도 use_previous_table=true. "
              "직전 질문과 같은 지표를 묻고 지역·연도·분류(성별·연령·항목)만 바꾸거나 더해도 true. 지역을 더해 비교하면 두 지역을 모두 쓴다.\n"
              "3. 지표만 바꾼 이어 묻기: 조건(연도·지역)은 이어받고 지표가 다르면 use_previous_table=false이고, "
              "standalone_question은 직전 조건을 채운 문장이다.\n"
              "4. 새 질문: 이번 질문이 혼자서 뜻이 통하는 다른 주제면 use_previous_table=false, standalone_question은 이번 질문 그대로.\n"
              "직전 질문에 지표가 둘 이상이면: 이번 질문이 지표를 말하지 않으면 지표를 모두 남기고, 하나를 말하면 그 지표만 남긴다. "
              "이번 질문이 말한 지표를 직전 질문의 다른 지표로 바꾸지 마라.\n"
              "쓰기 규칙: standalone_question은 직전 질문과 이번 질문에 있는 낱말·숫자만으로 만든다. 직전 질문 문장을 살리고 "
              "바뀐 조건 낱말만 바꾼다. 같은 뜻이라도 다른 낱말로 바꾸지 말고(예: '태어난 아이'를 '출생아'로 바꾸지 않음), "
              "질문에 없는 지역·지표·분류·숫자를 덧붙이지 마라. 연도를 계산하지 마라(이번 질문에 연도가 있으면 그대로 쓴다). "
              "표가 실제로 있는지는 판단하지 마라.\n"
              f"다른 말 없이 JSON 객체 한 줄로만 답하라. 키:\n{fields}\n\n예시:\n{examples}")

    def read(previous: str, question: str) -> LLMReading:
        reply = chat_model.invoke([("system", system), ("human", f"직전 질문: {previous}\n이번 질문: {question}")])
        return parse_llm_reading(str(reply.content))

    return read


# ---------------------------------------------------------------- 해석기
def read_turn(question: str, *, active_table: str | None, active_question: str | None,
              parse: Callable[[str], ParsedQuery], mode: Mode = "hybrid", llm: LLMReader | None = None,
              today: date | None = None, ops: bool = False) -> Reading:
    """이번 턴의 Reading. hybrid: 규칙 → (판단 보류면) LLM → (그래도 없으면) 원문으로 새 검색.
    llm(T3-95 기본): 매 턴 LLM이 먼저 해석하고 코드가 검사한다. LLM이 없거나 장애일 때만 규칙으로 대신한다."""
    wants_chart, kind = chart_request(question)
    fresh = Reading(resolved_question=question, chart_type=kind)
    if not active_question:  # 규칙 1
        return fresh
    if not active_table:
        # 직전 턴이 표 없이 끝남(검색 거절). 직전 질문의 조건은 이어받되 다시 쓸 표는 없다: 채운 문장으로 새로 찾는다
        got = read_turn(question, active_table="-", active_question=active_question, parse=parse, mode=mode, llm=llm,
                        today=today, ops=ops)
        if got.chart_only:
            return fresh
        return got.model_copy(update={"use_previous_table": False})
    previous = active_question
    if mode == "llm":
        return (_llm_first(question, previous, parse, llm, wants_chart, kind, today, ops)
                or _carried_search(question, previous, parse, kind) or fresh)
    decided = _rules(question, previous, parse, wants_chart, kind, today)
    if decided is not None:
        return decided
    if mode == "rules" or not previous:
        return fresh
    if llm is None:
        return _carried_search(question, previous, parse, kind) or fresh
    try:
        got = llm(previous, question)
    except Exception:  # noqa: BLE001 - LLM 장애: 짧은 이어 묻기는 직전 질문을 붙여 찾고, 아니면 원문으로 새 검색
        return _carried_search(question, previous, parse, kind) or fresh
    if got.chart_only:
        return Reading(use_previous_table=True, resolved_question=previous, chart_type=got.chart_type,
                       chart_only=True, by="llm")
    verified = verify_reading(got, previous, question, parse, ops)
    # LLM이 독립 질문에 직전 질문의 낱말을 빌려 썼는데 use_previous_table을 false로 답하는 일이 있다(HCX-005 실측:
    # "울산 쪽 숫자도 알려줘" → "2024년 울산 외국인 주민은 몇 명이야?", false). 문장이 검증을 통과했고 직전 질문에서
    # 빌린 낱말이 있으면, 판단 값보다 문장을 믿고 이월로 본다.
    follow_up = got.use_previous_table or (verified and bool(_borrowed(got.standalone_question, question)))
    if not follow_up:
        # 새 질문이면 LLM이 다시 쓴 문장이 아니라 사용자 원문으로 검색한다(LLM의 영향을 이월 턴으로 좁힘)
        return Reading(resolved_question=question, chart_type=got.chart_type or kind, by="llm")
    if not verified:
        return fresh
    return Reading(use_previous_table=True, resolved_question=got.standalone_question,
                   chart_type=got.chart_type or kind, by="llm")


def _llm_first(question: str, previous: str, parse: Callable[[str], ParsedQuery], llm: LLMReader | None,
               wants_chart: bool, kind: ChartType | None, today: date | None = None, ops: bool = False) -> Reading | None:
    """llm 모드(T3-95): 규칙 필터 없이 LLM(27B)이 이어 묻기를 해석한다. None이면 원문으로 새 검색.

    - 상대 연도("작년은?", "전년은?")는 코드가 계산해 LLM 입력에 넣는다(숫자는 코드, absolute_year: 오늘 · 직전 연도 기준, T3-114).
    - LLM 문장은 verify_reading이 검사한다(직전·이번 질문에 없는 숫자·시도·낱말이면 버리고 원문 검색).
    - use_previous_table=false인데 문장이 원문과 다르면 "지표를 바꾼 이월"이다: 조건을 채운 문장으로 새로 찾는다.
    - LLM이 없거나 장애면 규칙(_rules)으로 대신한다(서비스가 후속 질문을 통째로 잃지 않게).
    """
    if llm is None or not previous:
        return _rules(question, previous, parse, wants_chart, kind, today) if previous else None
    asked = absolute_year(question, parse(previous), today) or question
    try:
        got = llm(previous, asked)
    except Exception:  # noqa: BLE001 - LLM 장애: 규칙으로 대신한다
        return _rules(question, previous, parse, wants_chart, kind, today)
    if got.chart_only:
        return Reading(use_previous_table=True, resolved_question=previous, chart_type=got.chart_type or kind,
                       chart_only=True, by="llm")
    if not verify_reading(got, previous, asked, parse, ops):
        return None
    standalone = got.standalone_question.strip() or question
    # "그 표에서 출산율"처럼 직전 표를 가리키면 지표가 바뀌어도 직전 표에 묻는다(30시나리오 측정: 27B가 새 검색을 고름)
    same_table = got.use_previous_table or refers_to_previous_table(question)
    return Reading(use_previous_table=same_table, resolved_question=standalone,
                   chart_type=got.chart_type or kind, by="llm")


def _carried_search(question: str, previous: str, parse: Callable[[str], ParsedQuery],
                    kind: ChartType | None) -> Reading | None:
    """해석 결과가 없을 때(LLM 없음·장애·검사 탈락)의 대체 경로(T3-95). 지표 없는 짧은 이어 묻기("남자는?")를 원문으로
    새로 찾으면 엉뚱한 표로 답한다. 직전 질문을 앞에 붙인 문장으로 새로 찾는다. 해당하지 않으면 None."""
    if not previous or parse(question).measures:
        return None
    # "그럼 2020년부터 지금까지 증감 추이는 어땠어?"처럼 지표 없이 이어 묻는 말로 시작하면 길어도 직전 지표를 이어받는다
    # (관리자 사례 9df885ce…: 길이 기준에 걸려 원문만으로 찾고 엉뚱한 지표로 답함).
    # ponytail: 문두 접속어 목록 휴리스틱. 놓치는 표현이 쌓이면 understand 판단(이어 묻기 여부)을 여기로 넘긴다
    if len(leftover(question)) >= 2 * NEW_QUESTION_CHARS and not FOLLOW_ON.match(question):
        return None
    return Reading(resolved_question=f"{previous} {question}", chart_type=kind, by="rule")


def _rules(question: str, previous: str, parse: Callable[[str], ParsedQuery], wants_chart: bool,
           kind: ChartType | None, today: date | None = None) -> Reading | None:
    """규칙 2~6. 판단하지 못하면 None."""
    rest = leftover(question)
    current = parse(question)
    slots = bool(current.regions or current.period_start or current.period_end or current.dimensions or current.recent)
    if wants_chart and not slots and not current.measures and len(rest) < 2 * NEW_QUESTION_CHARS:  # 규칙 2: 차트만
        return Reading(use_previous_table=True, resolved_question=previous or question, chart_type=kind,
                       chart_only=True, by="rule")
    if refers_to_previous_table(question):  # 규칙 3: 지시어
        return Reading(use_previous_table=True, resolved_question=question, chart_type=kind, by="rule")
    if len(rest) >= NEW_QUESTION_CHARS or current.measures:  # 규칙 4: 새 질문
        return Reading(resolved_question=question, chart_type=kind, by="rule")
    prev = parse(previous) if previous else None
    if prev is not None and (absolute := absolute_year(question, prev, today)):
        current = parse(absolute)  # 규칙 5: 상대 연도는 코드가 계산한 연도로 읽는다
    if prev is not None and (current.regions or current.period_start or CORRECTION.search(question)):
        rewritten = carry_over(previous, prev, current)  # 규칙 5: 이월 (남는 내용은 위 규칙 4로 6자 미만)
        if rewritten is not None:
            return Reading(use_previous_table=True, resolved_question=rewritten, chart_type=kind, by="rule")
    return None  # 규칙 6: 판단 보류
