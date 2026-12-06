"""답 직전 검사 (T3-109 S1·S2): 실전 1 답이 나온 직후, 코드로(LLM 없음) 질문과 답을 대조한다.

summarize_stat 툴 안에서 돈다(services/statistics.py). 모든 실전 1 호출이 그 툴을 지나므로 단일·다중 표·분해 턴 모두
같은 검사를 받는다. 검사 함수는 순수 함수이고, 답을 바꾸는 것은 `apply_checks` 하나다. 스위치(AGENT_REGION_CHECK,
AGENT_CALC_CHECK)가 off면 툴은 이 모듈을 부르지 않는다(기존과 바이트 동일).

- S1 `region_conflict`: 질문 시도(실전 2 parse regions) 중 어느 것도 답이 읽은 칸의 지역 라벨에 없으면 거절
  (다른 시도를 읽음 = region_swap, 전국·계만 읽음 = region_whole). 지역 판단은 분류 이름이 아니라 라벨로 한다.
  parse가 지역을 읽지 못한 질문(영문 지명·한글 오타 지명)은 이 과제 범위 밖이다(다음 과제, plans/T3-109.md).
- S2 `calc_gap`: 질문이 실전 1 계획이 담지 못하는 계산(조건에 맞는 곳 세기·N년 연속 등)을 묻는데 답이 "답함"이면
  거절 + 대신 보여 줄 수 있는 것 안내. 답이 읽은 칸이 이미 그 값(개수 지표, 비율, 평균 등)이면 통과.

모르면 막지 않는다: 지역 라벨을 하나도 알아보지 못했거나 알아보지 못한 지역 라벨이 섞였거나, 표가 질문 시도를
갖지 않거나 한 시도 전용 표이면(전체 판정만) 판단하지 않는다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from kosis_ai.schemas import Fact, Refusal, StatAnswer
from kosis_rag.shared.vocab import REGION_WORDS, SIDO_LABELS, SIDO_ORDER

WHOLE = "전체"  # 전국·계 같은 지역 전체 라벨
WHOLE_LABELS = frozenset({"전국", "계", "합계", "총계", "소계", "전체", "동부", "읍부", "면부"})
# 분류 이름이 지역 분류임을 알려 주는 말 (라벨로 알아보지 못한 '전국'만 있는 분류도 지역 분류로 본다)
REGION_KEY = re.compile(r"지역|행정구역|시도|시·도|시군구|시·군·구|읍면동|권역")

# 지역 낱말 바로 뒤의 제외·기준 말: "서울 제외한 전국", "수도권 외 지역", "서울 다음으로", "서울보다 많은",
# "서울이 아닌" → 그 지역은 답 대상이 아니므로 판단하지 않는다
_REGION_ALT = "|".join(sorted((re.escape(w) for w in REGION_WORDS), key=len, reverse=True))
EXCLUDED = re.compile(rf"(?:{_REGION_ALT})\S{{0,4}}\s*(?:제외|빼고|뺀|말고|이외|나머지|외에|외(?![가-힣])|다음으로|보다|아닌)")
# 경제 뜻의 '경기' (실전 2 NOT_GYEONGGI가 놓치는 말까지): 지역 '경기도'로 보지 않는다.
# 계획 원문(경기 단독이면 판단 안 함) 대신 낱말 목록: "경기 인구"처럼 경기도를 줄여 말한 흔한 질문의 대조를 끄지 않으려고.
# 범위(표 색인)에 경제 '경기' 표가 없어 남은 위험이 낮다(plans/T3-109-fable-review.md 범위 재확인).
ECONOMY_GYEONGGI = re.compile(r"경기\s*(?:불황|호황|침체|악화|부진|과열|둔화|회복|상황|변동|동향|지수|순환|전망|부양|활성"
                              r"|(?:가|이)\s*(?:어렵|좋|나쁘|안\s*좋|풀리))")
GYEONGGI_PLACE = re.compile(r"경기도|경기\s*지역|경기권")

# S2 계산 종류 말 (닫힌 일반 목록, 특정 문항 맞춤 없음). 리뷰 2: "몇 개월"·"개인" 제외, 뒤에 다른 계산이 오면 개수가 아님
COUNT_WORD = re.compile(r"몇\s*(?:개국|개|곳|군데)")
# 개수 세기는 "조건에 맞는 지역·분류가 몇 개"일 때만 (리뷰 B1): 조건 말이 있어야 하고, 세는 대상이 지역·분류 말이거나
# 단위가 곳·군데·개국이어야 한다. "평균 사용방수는 몇 개", "사업체는 서울에 몇 개"는 표의 값을 묻는 단순 조회다.
COUNT_COND = re.compile(r"이상|이하|초과|미만|넘|보다\s*(?:많|적|높|낮|크|작)|늘어난|줄어든|증가한|감소한|상승한|하락한")
COUNT_TARGET = re.compile(r"(?:시도|시군구|시|군|구|도|읍|면|동|곳|지역|도시|나라|국가|광역시|자치구)\s*(?:들)?\s*"
                          r"(?:은|는|이|가|중에?|중에서)?\s*(?:전국에\s*|모두\s*|총\s*|전부\s*)?$")
COUNT_PLACE_UNIT = re.compile(r"몇\s*(?:개국|곳|군데)")
# 답이 읽은 칸이 이미 개수 지표면 그 값이 답이다 (행정구역수 표 단위 '개', 사업체 '사례수'): 통과
COUNT_UNITS = frozenset({"개", "곳", "개소", "업체", "개국", "개수"})
PERSON_UNITS = frozenset({"명", "천명", "만명", "백명", "인", "가구", "천가구", "만가구", "호"})
COUNT_TAIL_OK = re.compile(r"(?:인지|인가|이나|이야|일까|이에요|예요|이|가|야|나|은|는|정도|쯤|있|되|돼|임|입니|였|이었)")
COUNT_TAIL_SPACED = re.compile(r"(?:있|되|돼|정도|쯤|인지|인가|이야|야|나요|일까)")
COUNT_TAIL_CALC =re.compile(r"합계|합|평균|비율|비중|인구|총|값|규모|수치")
COUNT_OVER = re.compile(r"(?:넘|초과|이상|미만|이하)\S{0,3}\s*(?:시도|곳|지역|나라|국가)\S{0,2}\s*(?:수|몇|개수)")
STREAK = re.compile(r"\d+\s*년\s*연속|연속\s*\d+\s*년")
PER_DAY = re.compile(r"하루\s*평균")
RATIO = re.compile(r"몇\s*배|(?:증가|감소|증감|변화|상승|하락|성장)\s*[률율]|몇\s*(?:%|퍼센트|프로)|비율|비중|구성비|퍼센트|%"
                   r"|\d[\d,]*\s*(?:만|천|백)?\s*(?:명|가구|인)\s*당")
FIRST_CROSS = re.compile(r"처음\s*(?:으로)?\s*\S{0,4}(?:넘|돌파|떨어|밑돌|아래)")
MIN_RECENT = re.compile(r"최근\s*\d+\s*년\s*(?:중|동안)\S{0,6}\s*(?:가장|제일)\s*(?:적|낮|작)")
DISTRICT_AVG = re.compile(r"(?:구|군|시|시도|지역)\s*별\s*평균")

# 거절·안내를 할 수 있는 종류. first_cross·min_recent는 실전 1 답의 사실로 "그 계산을 했는지" 알 수 없어(find·min은
# 기존 칸 사실을 가리킬 뿐 표시가 없음) 감지만 하고(재생 집계용) 거절하지 않는다.
CALC_KINDS = ("count", "streak", "per_day", "ratio", "district_avg")
CALC_ON = ("count", "streak")  # AGENT_CALC_CHECK=on: 실전 1이 아예 못 하는 종류만 (가능 종류는 재생 후 목록으로 켠다)
CALC_TEXT = {
    "count": "조건에 맞는 곳이 몇 개인지 세기",
    "streak": "몇 년 연속인지 판정",
    "per_day": "하루 평균(날짜 수로 나누기)",
    "ratio": "비율·배수 계산",
    "district_avg": "지역별 평균",
}

REGION_REFUSAL = "질문하신 지역({asked})의 값을 이 표에서 읽지 못해 답하지 않았습니다."
CALC_REFUSAL = "'{what}'는 아직 계산하지 못해 답하지 않았습니다."


# ---------------------------------------------------------------- 지역 라벨 읽기

def label_regions(label: str, sigungu: dict[str, list[str]] | None = None) -> set[str] | None:
    """라벨 하나 → 시도 정식 이름 집합, 전체 라벨이면 {WHOLE}, 알아보지 못하면 None.

    순서: 전체 라벨 → 시도 이름(옛 이름 포함) → 묶음 말(수도권 등) → 앞 낱말이 시도("서울특별시 중구") → 시군구 사전
    (이름이 여러 시도에 걸리면 그 시도 모두)."""
    text = label.strip()
    if not text:
        return None
    if text in WHOLE_LABELS:
        return {WHOLE}
    if text in SIDO_LABELS:
        return {SIDO_LABELS[text]}
    if text in REGION_WORDS:
        return set(REGION_WORDS[text])
    head = text.split()[0]
    if head in SIDO_LABELS:
        return {SIDO_LABELS[head]}
    if sigungu and text in sigungu and sigungu[text]:
        return set(sigungu[text])
    return None


@dataclass
class ReadRegions:
    """답이 읽은 칸(source_ref가 있는 사실)의 지역 분류 라벨에서 알아본 것."""

    sido: set[str] = field(default_factory=set)  # 알아본 시도
    whole: bool = False  # 전국·계 같은 전체 라벨을 읽음
    unknown: bool = False  # 지역 분류에서 알아보지 못한 라벨(읍면동 등)을 읽음
    labels: list[str] = field(default_factory=list)  # 지역 분류의 라벨 (기록용)


def read_facts(answer: StatAnswer) -> list[Fact]:
    return [f for f in answer.result.facts if f.source_ref]


def read_regions(answer: StatAnswer, sigungu: dict[str, list[str]] | None = None) -> ReadRegions:
    """지역 분류(이름이 지역·행정구역 등이거나, 라벨 하나라도 시도·시군구로 알아본 분류)의 라벨만 본다.
    성별 '계' 같은 다른 분류의 전체 라벨은 지역 전체로 세지 않는다."""
    facts = read_facts(answer)
    regional: set[str] = set()
    for f in facts:
        for key, label in (f.dims or {}).items():
            found = label_regions(label, sigungu)
            if REGION_KEY.search(key) or (found and WHOLE not in found):
                regional.add(key)
    out = ReadRegions()
    for f in facts:
        for key, label in (f.dims or {}).items():
            if key not in regional:
                continue
            out.labels.append(label)
            found = label_regions(label, sigungu)
            if not found:
                out.unknown = True
                continue
            if WHOLE in found:
                out.whole = True
            else:
                out.sido |= found
    out.labels = list(dict.fromkeys(out.labels))
    return out


def ordered(names: set[str]) -> list[str]:
    return [n for n in SIDO_ORDER if n in names]


# ---------------------------------------------------------------- S1 지역 어긋남

@dataclass
class RegionCheck:
    kind: str  # region_swap | region_whole
    asked: list[str]
    read: list[str]

    def record(self) -> dict:
        """툴 span 속성 answer_check: 지역 이름만 남긴다(질문 원문은 남기지 않음)."""
        return {"kind": self.kind, "asked": self.asked, "read": self.read}


def asked_regions(question: str, asked: list[str] | None) -> set[str]:
    """parse regions에서 경제 뜻의 '경기'를 뺀다(지역 '경기도'를 따로 말하지 않았을 때만)."""
    names = set(asked or [])
    if "경기도" in names and ECONOMY_GYEONGGI.search(question) and not GYEONGGI_PLACE.search(question):
        names.discard("경기도")
    return names


def region_conflict(question: str, asked: list[str] | None, answer: StatAnswer, *,
                    sigungu: dict[str, list[str]] | None = None,
                    table_regions: set[str] | None = None) -> RegionCheck | None:
    """질문 시도 중 어느 것도 읽은 칸에 없으면 RegionCheck, 아니면(또는 판단할 수 없으면) None.

    In: asked = 실전 2 parse가 읽은 시도 정식 이름; table_regions = 답이 읽은 표(들)가 가진 시도 이름
        (실전 2 table_regions, 지역 분류가 없거나 모르면 None → 판단하지 않음).
    판단하지 않는 경우: 답함이 아님, 질문 시도 없음, 표가 질문 시도를 갖지 않음, 지역 낱말 뒤 제외·기준 말, 읽은 칸에서
        지역 라벨을 하나도 알아보지 못함. 일부만 읽은 비교(대구·부산 중 대구만)는 통과.
        region_whole은 더 좁게: 한 시도 전용 표(표 시도가 하나: 그 표의 '계'는 그 시도 합계)이거나 알아보지 못한
        지역 라벨(신북읍 등, 질문 지역일 수 있음)이 섞였으면 판단하지 않는다."""
    if answer.outcome != "answered":
        return None
    names = asked_regions(question, asked)
    if not names or table_regions is None or not (names & table_regions):
        return None
    if EXCLUDED.search(question):
        return None
    read = read_regions(answer, sigungu)
    if names & read.sido:
        return None
    if read.sido:
        return RegionCheck("region_swap", ordered(names), ordered(read.sido))
    if read.whole and not read.unknown and len(table_regions) > 1:
        return RegionCheck("region_whole", ordered(names), [WHOLE])
    return None


# ---------------------------------------------------------------- S2 계획이 담지 못하는 계산

@dataclass
class CalcGap:
    kind: str
    available: str | None

    def record(self) -> dict:
        return {"kind": f"calc_{self.kind}"}


def _is_count(question: str) -> bool:
    """조건에 맞는 지역·분류의 개수를 묻는가. 조건 말(이상·넘는 등)이 없으면 단순 조회로 본다(리뷰 B1)."""
    if COUNT_OVER.search(question):
        return True
    for m in COUNT_WORD.finditer(question):
        before = question[:m.start()]
        if not COUNT_COND.search(before):
            continue  # 평균 사용방수는 몇 개 / 사업체는 서울에 몇 개: 표의 값을 읽으면 된다
        if not (COUNT_PLACE_UNIT.match(question, m.start()) or COUNT_TARGET.search(before)):
            continue  # 세는 대상이 지역·분류가 아님 (10인 이상 사업체는 몇 개)
        tail = re.sub(r"[?？.!~\s]+$", "", question[m.end():]).strip()
        if not tail:
            return True
        if question[m.end():m.end() + 1] == "월" or COUNT_TAIL_CALC.search(tail):
            continue  # 몇 개월 / 몇 개 시도의 인구 합계
        first = tail.split()[0]
        spaced = question[m.end():m.end() + 1].isspace()  # 띄어 쓴 다음 말은 조사가 아니라 낱말: 있다·되다·정도만 본다
        ok = COUNT_TAIL_SPACED.match(first) if spaced else COUNT_TAIL_OK.match(first)
        if ok and len(tail.split()) <= 3:
            return True  # 몇 곳이야? / 몇 개인지 알려줘 / 몇 개 있어?
    return False


def detect_kinds(question: str) -> list[str]:
    """질문의 계산 종류 말 (감지 순서 = 판정 순서). first_cross·min_recent는 감지만(재생 집계용)."""
    kinds = []
    if _is_count(question):
        kinds.append("count")
    if STREAK.search(question):
        kinds.append("streak")
    if PER_DAY.search(question):
        kinds.append("per_day")
    if RATIO.search(question):
        kinds.append("ratio")
    if DISTRICT_AVG.search(question):
        kinds.append("district_avg")
    if FIRST_CROSS.search(question):
        kinds.append("first_cross")
    if MIN_RECENT.search(question):
        kinds.append("min_recent")
    return kinds


def count_cell(fact: Fact) -> bool:
    """개수 지표 칸: 단위가 개·곳·개소 등이거나, 단위가 사람·가구가 아니면서 라벨이 '수'로 끝남(구수·사례수).
    실전 1 계획(AggFn)에는 count가 없어, 조건에 맞는 곳을 세는 질문은 이런 칸을 읽었을 때만 답할 수 있다."""
    unit = (fact.unit or "").strip()
    if unit in COUNT_UNITS:
        return True
    if unit in PERSON_UNITS:
        return False
    return any(v.strip().endswith("수") for v in (fact.dims or {}).values())


_AVG = re.compile(r"^\(\s*\w+(?:\s*\+\s*\w+)+\s*\)\s*/\s*\d+$")


def calc_done(kind: str, answer: StatAnswer) -> bool:
    """답이 그 계산을 했는가 (실전 1 파생 사실 표기: plan_engine aggregate `(f1 + f2) / 2`, combine `f1 / f2 * 100` 등)."""
    facts = answer.result.facts
    labels = " ".join(v for f in read_facts(answer) for v in (f.dims or {}).values())
    units = " ".join(f.unit or "" for f in facts)
    if kind == "count":
        return any(count_cell(f) for f in read_facts(answer))  # 읽은 칸이 이미 개수(행정구역수·사례수)면 그 값이 답
    if kind == "streak":
        return False  # 실전 1 계획(PlanV3)이 표현하지 못함: 연속 구간 판정 없음
    if kind == "per_day":
        return bool(re.search(r"일평균|하루|일당", labels + " " + units))  # 지표 자체가 일평균이면 그 값
    if kind == "ratio":
        return any(f.unit in ("%", "%p", "배") or f.measure_kind == "ratio"
                   or (f.derivation and "/" in f.derivation and not _AVG.match(f.derivation)) for f in facts) \
            or bool(re.search(r"[률율]|비율|비중|구성비", labels))
    if kind == "district_avg":
        return any((f.derivation and _AVG.match(f.derivation)) or f.measure_kind == "average"
                   or "평균" in (f.note or "") for f in facts) or "평균" in labels
    return True


def available_text(answer: StatAnswer) -> str | None:
    """거절 때 대신 보여 줄 수 있는 것 (숫자 값 없이): 읽은 칸의 시점과 라벨."""
    facts = read_facts(answer)
    if not facts:
        return None
    periods = sorted({f.period[:4] for f in facts if f.period})
    labels = list(dict.fromkeys(v for f in facts for v in (f.dims or {}).values()
                                if v.strip() and v.strip() not in WHOLE_LABELS))  # '전국 · 계' 같은 말은 빼고
    when = f"{periods[0]}년" if len(periods) == 1 else f"{periods[0]}~{periods[-1]}년" if periods else ""
    what = " · ".join(labels[:4]) + (" 등" if len(labels) > 4 else "")
    return f"{when} {what} 값은 보여 드릴 수 있습니다.".strip()


def calc_gap(question: str, answer: StatAnswer, kinds: tuple[str, ...] | list[str]) -> CalcGap | None:
    """허용 목록(kinds)의 계산 종류를 물었는데 답이 그 계산을 하지 않았으면 CalcGap."""
    if answer.outcome != "answered" or not kinds:
        return None
    for kind in detect_kinds(question):
        if kind in kinds and not calc_done(kind, answer):
            return CalcGap(kind, available_text(answer))
    return None


def parse_calc_check(value: str) -> tuple[str, ...]:
    """AGENT_CALC_CHECK: off | on(= count,streak) | 쉼표 목록(CALC_KINDS 중). 모르는 값은 ValueError."""
    text = (value or "off").strip().lower()
    if text in ("", "off"):
        return ()
    if text == "on":
        return CALC_ON
    kinds = tuple(dict.fromkeys(k.strip() for k in text.split(",") if k.strip()))
    unknown = [k for k in kinds if k not in CALC_KINDS]
    if unknown:
        raise ValueError(f"AGENT_CALC_CHECK kinds must be among {CALC_KINDS}, not {unknown}")
    return kinds


# ---------------------------------------------------------------- 답 바꾸기

def refused(answer: StatAnswer, reason: str, message: str, available: str | None = None) -> StatAnswer:
    """읽은 숫자·문장·차트 없이 거절로 바꾼다. 출처(표)는 남긴다. 대신 보여 줄 것은 refusal.available에만 둔다
    (화면이 '대신 확인할 수 있는 범위:'로 따로 보여 주므로 text에 붙이면 두 번 나온다)."""
    return StatAnswer(outcome="refused", query=answer.query, text=message,
                      refusal=Refusal(reason=reason, message=message, available=available),
                      source=answer.source, sources=answer.sources, default_applied=answer.default_applied)


def apply_checks(question: str, regions: list[str] | None, answer: StatAnswer, *, region_check: bool,
                 calc_kinds: tuple[str, ...] | list[str] = (), sigungu: dict[str, list[str]] | None = None,
                 table_regions: set[str] | None = None) -> tuple[StatAnswer, dict] | None:
    """켜진 검사를 순서대로(S1 → S2) 돌려 처음 걸린 것으로 답을 바꾼다. 걸린 것이 없으면 None.
    Out: (바뀐 답, span 속성 answer_check 값)."""
    if region_check:
        if check := region_conflict(question, regions, answer, sigungu=sigungu, table_regions=table_regions):
            message = REGION_REFUSAL.format(asked=", ".join(check.asked))
            return refused(answer, "class_mismatch", message), check.record()
    if gap := calc_gap(question, answer, calc_kinds):
        message = CALC_REFUSAL.format(what=CALC_TEXT[gap.kind])
        return refused(answer, "out_of_scope", message, gap.available), gap.record()
    return None



_CALC_REFUSAL = re.compile("^" + re.escape(CALC_REFUSAL).replace(re.escape("{what}"), ".+") + "$")


def calc_refused(answer: StatAnswer | None) -> bool:
    """S2가 바꾼 거절인가: 표가 틀린 것이 아니라 계산을 못 하는 것이라, 다시 검색하거나 다른 표로 다시 묻지 않는다
    (리뷰 should-fix 6: out_of_scope라 이월 턴이면 재검색·실전 1 재호출이 일어났음)."""
    refusal = answer.refusal if answer is not None else None
    return bool(refusal and refusal.reason == "out_of_scope" and _CALC_REFUSAL.match(refusal.message or ""))


def check_span(record: dict, at_ms: float) -> dict:
    """StatOutput.spans에 덧붙이는 단계 기록 (observability/tracing._step_spans가 툴 span 아래 span으로 남김)."""
    return {"name": "answer_check", "start_ms": at_ms, "duration_ms": 0.0, "status": "ok",
            "attributes": {"answer_check": json.dumps(record, ensure_ascii=False)}}


# ---------------------------------------------------------------- T3-110 C: 질문 꼴 ↔ 답 꼴
# 실서버 QA55(plans/T3-110.md)에서 숫자는 맞지만 질문이 원한 꼴이 아닌 답: 시도별인데 한 곳, 상위 N인데 N보다 적음,
# 차이·비율을 물었는데 계산한 값이 없음, 출생아 수를 물었는데 출생성비를 읽음. 걸리면 툴이 실전 1을 chain 모드로 한 번 더
# 부르고(statistics.py), 그래도 걸리면 bare 답 대신 정직한 부분 답(문장 끝 안내) 또는 거절(지표 어긋남)로 바꾼다.

BY_REGION = re.compile(r"(?:시도|시·도|지역|광역시도|시군구)\s*별|모든\s*(?:시도|지역)|전국\s*각\s*(?:시도|지역)")
TOP_N = re.compile(r"(?:top|TOP|Top|상위|탑)\s*(\d+)|(\d+)\s*(?:위\s*까지|개\s*(?:시도|지역)|곳)")
DIFF = re.compile(r"차이|몇\s*(?:명|건|개|가구)?\s*(?:더\s*)?(?:많|적)|얼마나\s*(?:더\s*)?(?:많|적|늘|줄)|대비|증감")
COUNT_ASK = re.compile(r"(?:출생아|사망자|혼인|이혼|인구|가구)\s*(?:수|건수)|몇\s*(?:명|건)")
RATE_LABEL = re.compile(r"성비|[율률]|비율|구성비")
SHAPE_TEXT = {
    "by_region": "시도별 값 전체",
    "top_n": "질문하신 순위 수만큼의 지역",
    "calc": "질문하신 계산(차이·비율) 값",
    "item": "질문하신 지표",
}
PARTIAL_NOTE = "참고: 이 표에서 읽은 값만 보여 드렸습니다. 아직 답하지 못한 부분: {what}."
UNVERIFIED_REFUSAL = "질문하신 꼴({what})로 코드가 계산한 값을 얻지 못해 답하지 않았습니다."
ITEM_REFUSAL = "질문하신 지표 대신 다른 항목({label})을 읽어 답하지 않았습니다."


PAREN = re.compile(r"\([^)]*\)")  # 추계 시나리오 설명 "중위 추계(…출산율-중위…)"의 '율'을 지표로 읽지 않는다 (F01·A04)


def _fact_labels(fact: Fact) -> str:
    return " ".join(PAREN.sub("", v) for v in (fact.dims or {}).values())


def _read_labels(answer: StatAnswer) -> list[str]:
    return [PAREN.sub("", v).strip() for f in read_facts(answer) for v in (f.dims or {}).values()]


def _ratio_done(answer: StatAnswer) -> bool:
    """calc_done("ratio")와 같되 라벨의 괄호 설명은 보지 않는다."""
    return any(f.unit in ("%", "%p", "배") or f.measure_kind == "ratio"
               or (f.derivation and "/" in f.derivation and not _AVG.match(f.derivation)) for f in answer.result.facts) \
        or any(RATE_LABEL.search(_fact_labels(f)) for f in read_facts(answer))


def shape_gap(question: str, answer: StatAnswer, sigungu: dict[str, list[str]] | None = None) -> str | None:
    """질문이 원한 답의 꼴과 실제 답이 어긋난 종류(SHAPE_TEXT 키), 맞거나 판단할 수 없으면 None. 순서 = 심각한 것부터."""
    if answer.outcome != "answered":
        return None
    labels = _read_labels(answer)
    # 지표 어긋남: 개수를 물었는데(비율 말 없음) 읽은 칸 라벨이 모두 비율·성비
    if COUNT_ASK.search(question) and not RATIO.search(question) and labels \
            and all(RATE_LABEL.search(_fact_labels(f)) for f in read_facts(answer)):
        return "item"
    read = read_regions(answer, sigungu)
    if BY_REGION.search(question) and len(read.sido) < 2 and not read.unknown:
        return "by_region"
    if m := TOP_N.search(question):
        want = int(m.group(1) or m.group(2))
        if 1 < want <= 17 and len(read.sido) < want and not read.unknown:  # 전국 하나만 읽어도 어긋남 (B04)
            return "top_n"
    derived = any(f.derivation for f in answer.result.facts)
    if DIFF.search(question) and not derived and len(read_facts(answer)) >= 2:
        return "calc"  # 값 두 개 이상을 읽고 계산한 값이 없음 (하나면 표가 이미 증감 지표일 수 있어 판단하지 않음)
    if RATIO.search(question) and not _ratio_done(answer):
        return "calc"
    return None


def shape_fallback(answer: StatAnswer, kind: str) -> tuple[StatAnswer, dict]:
    """두 번째 호출도 꼴이 어긋날 때: 지표 어긋남은 거절, 나머지는 읽은 값 + 정직한 부분 답 안내."""
    if kind == "item":
        label = next(iter(_read_labels(answer)), "다른 항목")
        return refused(answer, "class_mismatch", ITEM_REFUSAL.format(label=label), available_text(answer)), \
            {"kind": "shape_item"}
    if not answer.numbers_verified:  # 코드가 검증하지 않은 숫자(모델 답)에 안내만 붙이면 틀린 숫자가 남는다 (C01)
        return refused(answer, "out_of_scope", UNVERIFIED_REFUSAL.format(what=SHAPE_TEXT[kind]),
                       available_text(answer)), {"kind": f"shape_{kind}", "unverified": True}
    note = PARTIAL_NOTE.format(what=SHAPE_TEXT[kind])
    text = answer.text or ""
    body, sep, tail = text.partition("\n\n출처:")  # 안내는 출처 줄 앞에
    return answer.model_copy(update={"text": f"{body.rstrip()}\n{note}{sep}{tail}"}), {"kind": f"shape_{kind}"}
