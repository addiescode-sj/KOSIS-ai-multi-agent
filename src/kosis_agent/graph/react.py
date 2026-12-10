"""ReAct 단계 판단 (T3-03 옵션 B): 단계 경계마다 Thought → Action 한 번, Observation은 실제 툴 결과.

교재 7.1.2의 다섯 요소를 이 그래프에 맞춘 것:
- Thought      : 판단 근거 한 줄. 상태 `trace`에 단계별로 남는다(SSE·UI·평가에서 보임).
- Action       : 단계마다 코드가 정한 집합 중 하나. LLM이 집합 밖 값을 내면 그 판단을 버린다.
                   understand  template | clarify | rewrite | search
                   sufficiency sufficient | retry
                   plan        single | multi_table | decompose  (T3-102: 1차 리랭커 상위 표를 본 뒤)
- Action Input : 재작성 질의. 원문·이전 질문에 있는 숫자·시도·낱말만 쓸 수 있다(grounded, LLM이 조건을 지어내지 않음).
- Observation  : search_tables·summarize_stat 툴의 실제 결과. LLM이 만들지 않는다.
- Final Answer : 실전 1 답 문장(StatAnswer.text) 또는 코드 고정 템플릿. LLM이 답 문장을 쓰지 않는다.

understand는 매 턴 LLM이 먼저 판단한다(2026-11-24, 규칙 판단 제거). LLM이 없거나(키·서버 없음) 형식이 틀리면
검색으로 간다(ReAct 전 동작). 모델은 2차 리랭커와 같은 OpenAI 호환 서버의 Qwen이 기본이다(backend/app/config.py agent_llm).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from kosis_agent.graph.context import REGION_ALIASES, ChartType, _new_words, _numbers
from kosis_rag.parse.schemas import ParsedQuery

Steps = Literal["off", "a", "b"]  # off: LLM 판단 없음 · a: 이해 + 검색 거절 후 재작성 · b: a + 충분성 판단 + 표 계획
Slot = Literal["지표", "지역", "기간"]
SLOTS = ("지표", "지역", "기간")


def _slots(value) -> list[str]:
    """missing 정규화: Qwen이 null이나 목록 밖 이름("연도" 등)을 내도 판단 전체를 버리지 않고 아는 슬롯만 남긴다(2026-11-23 실측).

    문자열은 글자 단위로 돌지 않고 한 항목으로 본다(T3-69): 8B가 "지표"나 "지표: 혼인 건수, 지역: …" 같은 설명 문장을 주면
    "지표"만 슬롯으로 남고 설명 문장은 빈 목록이 된다. 목록·문자열이 아닌 값(dict 등)도 빈 목록."""
    items = [value] if isinstance(value, str) else value if isinstance(value, list) else []
    return [v for v in items if v in SLOTS]

# ---------------------------------------------------------------- 코드 고정 문장 (LLM 아님)
TEMPLATES = {
    "greeting": ("안녕하세요. 저는 국가데이터처(KOSIS) 통계표를 찾아 숫자로 답하고 차트로 보여 드리는 챗봇이에요. "
                 "\"2024년 서울 출생아 수 알려줘\"처럼 지표·지역·기간을 넣어 물어봐 주세요."),
    "not_statistics": ("저는 KOSIS 통계표로 답하는 챗봇이라 통계와 관련 없는 질문에는 답하지 못해요. "
                       "찾고 싶은 통계의 지표·지역·기간을 알려 주세요."),
}


def clarify_text(missing: list[str]) -> str:
    """되묻기 문장. 빠진 슬롯 이름만 코드가 끼운다."""
    slots = "·".join(dict.fromkeys(missing)) or "지표·지역·기간"
    return f"어떤 통계를 찾으시나요? {slots}을(를) 조금 더 구체적으로 알려 주시면 찾아볼게요."


# ---------------------------------------------------------------- LLM 출력 계약
# T3-114 지역 오타 되묻기: 모델은 낱말만 짚고, 정말 오타인지는 step_tools가 파서로 확인한다
UNCLEAR_REGION = "지역 이름 자리에 실제 지역 이름이 아닌 말(오타로 보임)이 있을 때만: 질문에 쓰인 그 말 그대로. 아니면 null"
REGION_GUESS = "unclear_region이 있을 때만: 가장 가까운 실제 시도·시군구 이름 하나. 모르면 null"


def _name(value) -> str | None:
    """빈 값 · "null" · 문자열 아닌 값은 None(판단 전체를 버리지 않는다)."""
    if not isinstance(value, str) or value.strip().lower() in ("", "null", "none"):
        return None
    return value.strip()


class UnderstandStep(BaseModel):
    thought: str = Field(description="판단 근거 한 줄")
    action: Literal["template", "clarify", "rewrite", "search"] = Field(
        description="template: 숫자·통계를 묻지 않는 말(인사·잡담·기능 문의 등). 통계를 묻는 질문은 KOSIS에 없을 것 같아도 template이 아니다 · "
                    "clarify: 통계 질문이지만 지표가 전혀 없어 무엇을 찾는지 알 수 없음 · "
                    "rewrite: 통계 질문인데 문장을 다듬어야 검색할 수 있음 · search: 그대로 검색해도 됨")
    kind: Literal["greeting", "not_statistics"] | None = Field(default=None, description="template일 때만: greeting 또는 not_statistics")
    missing: list[Slot] = Field(default_factory=list,
                                description="clarify일 때 반드시 채운다: 질문에 없는 것만 지표, 지역, 기간 중에서")
    unclear_region: str | None = Field(default=None, description=UNCLEAR_REGION)
    region_guess: str | None = Field(default=None, description=REGION_GUESS)

    _missing = field_validator("missing", mode="before")(lambda cls, v: _slots(v))
    _names = field_validator("unclear_region", "region_guess", mode="before")(lambda cls, v: _name(v))


Relation = Literal["new", "follow_up", "chart_only"]
RELATIONS = ("new", "follow_up", "chart_only")
CHART_TYPES = ("bar", "line", "pie", "stacked")


class TurnStep(BaseModel):
    """T3-108 joint 판단: 행동(UnderstandStep)과 이어 묻기 해석(context.LLMReading)을 한 번에 낸다.

    action만 엄격하다(목록 밖이면 판단 전체를 버리고 split 경로로 간다). 나머지 필드는 목록 밖 값·빈 값을 기본값으로 읽는다:
    해석 쪽 필드 하나가 틀려도 행동 판단은 살린다(재검토 2 4번)."""
    thought: str = Field(default="", description="판단 근거 한 줄")
    action: Literal["template", "clarify", "rewrite", "search"] = Field(
        description="template: 숫자·통계를 묻지 않는 말 · clarify: 무엇을 세는지 전혀 알 수 없음 · "
                    "rewrite: 새 통계 질문인데 문장을 다듬어야 검색할 수 있음 · search: 그대로 검색해도 됨(이어 묻기 포함)")
    kind: Literal["greeting", "not_statistics"] | None = Field(default=None, description="template일 때만: greeting 또는 not_statistics")
    missing: list[Slot] = Field(default_factory=list, description="clarify일 때만: 질문에 없는 것 지표, 지역, 기간 중에서")
    relation: Relation | None = Field(
        default=None, description="new: 이전 질문들과 다른 주제의 혼자 뜻이 통하는 질문 · follow_up: 이전 질문들의 조건·지표를 이어받는 말 · "
                                  "chart_only: 숫자는 그대로 두고 직전 답을 차트로만 다시 그려 달라는 말")
    standalone_question: str | None = Field(
        default=None, description="follow_up일 때만: 직전 확정 질문을 살려 바뀐 조건만 바꾼, 혼자 뜻이 통하는 한 문장. 아니면 null")
    use_previous_table: bool = Field(
        default=False, description="follow_up이고 직전 질문과 같은 지표를 지역·연도·분류만 바꿔 묻거나 '그 표'를 가리키면 true. 지표가 다르면 false")
    chart_type: ChartType | None = Field(default=None, description="차트를 요청했으면 bar, line, pie, stacked 중 하나. 아니면 null")
    unclear_region: str | None = Field(default=None, description=UNCLEAR_REGION)
    region_guess: str | None = Field(default=None, description=REGION_GUESS)

    _missing = field_validator("missing", mode="before")(lambda cls, v: _slots(v))
    _names = field_validator("unclear_region", "region_guess", mode="before")(lambda cls, v: _name(v))

    @field_validator("kind", mode="before")
    @classmethod
    def _kind(cls, v):
        return v if v in ("greeting", "not_statistics") else None

    @field_validator("relation", mode="before")
    @classmethod
    def _relation(cls, v):
        return v if v in RELATIONS else None

    @field_validator("chart_type", mode="before")
    @classmethod
    def _chart(cls, v):
        return v if v in CHART_TYPES else None

    @field_validator("standalone_question", mode="before")
    @classmethod
    def _standalone(cls, v):
        if not isinstance(v, str) or v.strip().lower() in ("", "null", "none"):
            return None
        return v.strip()

    @field_validator("use_previous_table", mode="before")
    @classmethod
    def _flag(cls, v):
        return v if isinstance(v, bool) else False

    @field_validator("thought", mode="before")
    @classmethod
    def _thought(cls, v):
        return v if isinstance(v, str) else ""


# understand 판단 문장. split(Judge.understand)과 joint(Judge.understand_turn)가 글자 그대로 같이 쓴다(재검토 2 5번)
UNDERSTAND_TASK = (
    "사용자 질문을 보고 다음 행동을 하나 고른다. 직전 질문을 이어 묻는 말(\"그 표로 그래프\", \"부산은?\", \"작년은?\")은 search다. "
    "그런 표가 있는지·그 연도 값이 있는지는 판단하지 마라. KOSIS에 없을 것 같다는 이유로 clarify를 고르지 마라. "
    "검색 단계가 표를 찾아 보고 없으면 거절한다. "
    "지표(무엇을 세는지: 인구·출생아 수·혼인 건수·근로자 수·비율 등)가 들어 있는 통계 질문은 조건이 아무리 세밀하거나 낯설어도 search다. "
    "clarify는 '통계 좀 알려줘', '그거 어때?'처럼 무엇을 세는지 전혀 알 수 없을 때만 고른다. 애매하면 search를 고른다. "
    "missing은 질문에 정말 없는 것의 이름만 [\"지표\", \"지역\", \"기간\"] 중에서 목록으로 쓴다(설명 문장 금지). "
    "kind는 template일 때만 쓰고 아니면 null.\n"
    "지역 오타: 지역 이름 자리에 실제 시도·시군구 이름이 아닌 말(오타로 보이는 말)이 있으면 고치지 말고 action은 clarify, "
    "missing은 [\"지역\"], unclear_region에 질문에 쓰인 그 말을 글자 그대로, region_guess에 가장 가까운 실제 지역 이름 하나"
    "(모르면 null)를 쓴다. 실제 지역 이름(서울·부산 같은 줄임말 포함)이나 지역이 아닌 낱말이면 이 규칙이 아니다. "
    "이 규칙이 아니면 unclear_region과 region_guess는 null.\n"
    "예: \"2022년 광쥬 혼인 건수\" → {\"thought\": \"'광쥬'는 실제 지역 이름이 아님\", \"action\": \"clarify\", \"kind\": null, "
    "\"missing\": [\"지역\"], \"unclear_region\": \"광쥬\", \"region_guess\": \"광주광역시\"}\n"
    "예: \"2010년 경상남도 동남아 출신 결혼이민자 수\" → "
    "{\"thought\": \"지표(결혼이민자 수)·지역·기간이 있음\", \"action\": \"search\", \"kind\": null, \"missing\": []}\n"
    "예: \"통계 좀 보여줘\" → {\"thought\": \"무엇을 세는지 없음\", \"action\": \"clarify\", \"kind\": null, \"missing\": [\"지표\"]}\n"
    "예: \"안녕하세요\" → {\"thought\": \"인사\", \"action\": \"template\", \"kind\": \"greeting\", \"missing\": []}\n"
    "예: \"오늘 점심 뭐 먹지?\" → {\"thought\": \"통계와 무관\", \"action\": \"template\", \"kind\": \"not_statistics\", \"missing\": []}")

# T3-108 joint: 이전 질문들이 있을 때 이어 묻기 해석을 같은 호출에서 정한다. 예시는 context.LLM_EXAMPLES와 같은 표현을
# 쓰지 않는 꼴별 하나씩(빌더 시나리오를 외우지 않게)
JOINT_TASK = (
    "\n\n이전 질문들이 함께 주어진다. 이번 질문이 그것을 이어 묻는 말인지(relation)와, 이어 묻는 말이면 어떻게 실행할지도 같이 정한다.\n"
    "- 이전 질문들을 이어 묻는 말이면 지표가 없어도(\"그럼 남자만\", \"비율은?\", \"작년은?\") clarify가 아니라 search다.\n"
    "- chart_only: 숫자·조건은 그대로 두고 직전 답을 그래프로 다시 그려 달라는 말. standalone_question은 null.\n"
    "- follow_up: 직전 확정 질문의 조건(연도·지역·분류)이나 지표를 이어받는 말. standalone_question은 직전 확정 질문 문장을 살리고 "
    "바뀐 조건 낱말만 바꾼 한 문장이다. 지역을 더해 비교하면 두 지역을 모두 쓴다. 직전 질문에 지표가 둘 이상이면 이번 질문이 "
    "지표를 말하지 않을 때 모두 남기고, 하나를 말하면 그 지표만 남긴다. 이번 질문이 말한 지표를 다른 지표로 바꾸지 마라.\n"
    "- new: 이번 질문이 혼자서 뜻이 통하는 다른 주제다. standalone_question은 null, use_previous_table은 false.\n"
    "쓰기 규칙: standalone_question에는 이전 질문들과 이번 질문에 있는 낱말·숫자만 쓴다. 같은 뜻이라도 다른 낱말로 바꾸지 말고, "
    "질문에 없는 지역·지표·분류·숫자를 덧붙이지 마라. 연도를 계산하지 마라(이번 질문에 연도가 있으면 그대로 쓴다). "
    "표가 실제로 있는지는 판단하지 마라. thought는 한 줄로 짧게.\n"
    "예: 직전 확정 질문 \"2023년 서울 혼인 건수는?\", 이번 질문 \"대구는?\" → {\"thought\": \"지역만 바꿈\", \"action\": \"search\", "
    "\"kind\": null, \"missing\": [], \"relation\": \"follow_up\", \"standalone_question\": \"2023년 대구 혼인 건수는?\", "
    "\"use_previous_table\": true, \"chart_type\": null}\n"
    "예: 직전 확정 질문 \"2021년 광주 고용률 알려줘\", 이번 질문 \"그럼 여자만\" → {\"thought\": \"분류를 더한 이어 묻기\", "
    "\"action\": \"search\", \"kind\": null, \"missing\": [], \"relation\": \"follow_up\", "
    "\"standalone_question\": \"2021년 광주 여자 고용률 알려줘\", \"use_previous_table\": true, \"chart_type\": null}\n"
    "예: 직전 확정 질문 \"2023년 서울 혼인 건수는?\", 이번 질문 \"이혼 건수는?\" → {\"thought\": \"조건은 잇고 지표가 바뀜\", "
    "\"action\": \"search\", \"kind\": null, \"missing\": [], \"relation\": \"follow_up\", "
    "\"standalone_question\": \"2023년 서울 이혼 건수는?\", \"use_previous_table\": false, \"chart_type\": null}\n"
    "예: 직전 확정 질문 \"2023년 서울 혼인 건수는?\", 이번 질문 \"인천 외국인 주민 수는?\" → {\"thought\": \"다른 주제\", "
    "\"action\": \"search\", \"kind\": null, \"missing\": [], \"relation\": \"new\", \"standalone_question\": null, "
    "\"use_previous_table\": false, \"chart_type\": null}\n"
    "예: 직전 확정 질문 \"2015년부터 2020년까지 합계출산율 추이\", 이번 질문 \"선 그래프로 그려줄래?\" → {\"thought\": \"차트만\", "
    "\"action\": \"search\", \"kind\": null, \"missing\": [], \"relation\": \"chart_only\", \"standalone_question\": null, "
    "\"use_previous_table\": true, \"chart_type\": \"line\"}")


def joint_human(question: str, history: list[str], previous: str | None, previous_result: str | None) -> str:
    """joint 판단의 입력. history = 이번 주제의 사용자 원문 질문들(오래된 순), previous = 직전 확정 질문(조건을 채운 문장),
    previous_result = 직전 결과 한 줄(코드가 만든 outcome + 표 이름). 숫자(직전 답 값)는 넣지 않는다."""
    lines = ["이전 질문들(오래된 순):", *(f"{n}. {q}" for n, q in enumerate(history, 1))]
    if previous:
        lines.append(f"직전 확정 질문: {previous}")
    if previous_result:
        lines.append(f"직전 결과: {previous_result}")
    lines.append(f"이번 질문: {question}")
    return "\n".join(lines)


class RewriteStep(BaseModel):
    thought: str = Field(description="무엇을 어떻게 고쳤는지 한 줄")
    question: str = Field(description="검색에 쓸 한 문장 질문. 주어진 문장에 있는 낱말·숫자·지역만 쓴다")


class YearBasis(BaseModel):
    """질문에 없던 연도를 재작성이 새로 쓴 근거(12/3, T3-104): 기준 연도가 있는 말(base)과 그것을 옮긴 질문의 말(phrase).
    해석은 모델이 하고, 코드(queries.broken)는 base의 연도가 원문 · 직전 질문에 있는지와 phrase가 이번 질문에 그대로
    있는지만 본다("한 살 어린", "3년 뒤", "그 이듬해" 같은 표현을 규칙으로 다 덮지 않는다)."""
    year: int = Field(description="새로 쓴 연도(네 자리)")
    base: str = Field(description="기준이 된 말. 원문이나 직전 질문에 있는 연도를 담은 그대로의 말(예: 2005년생)")
    phrase: str = Field(description="그 연도로 옮긴 이번 질문의 말 그대로(예: 한 살 어린)")


class QueriesStep(BaseModel):
    """T3-72: 한 번의 호출이 검색용 문장을 낸다(T3-113: 계산용 문장은 실전 1이 고른 표의 이름으로 다시 쓴다).
    null은 "원문이 이미 충분하다"는 뜻이다."""
    thought: str = Field(description="지표 · 지역 · 기간 · 조건을 차례로 뽑고, 상대 시점이 있으면 연도 계산을 적은 한 줄")
    search_query: str | None = Field(default=None, description="통계표 검색에 쓸 한 문장. 원문 그대로면 null")
    years: list[YearBasis] = Field(
        default_factory=list,
        description="문장에 질문에 없던 연도를 새로 썼을 때만: 연도마다 근거 하나. 없으면 []")

    @field_validator("search_query", mode="before")
    @classmethod
    def _blank(cls, value):
        """Qwen이 빈 문자열이나 "null" 글자를 내도 판단 전체를 버리지 않는다."""
        if isinstance(value, str) and value.strip().lower() in ("", "null", "none"):
            return None
        return value

    @field_validator("years", mode="before")
    @classmethod
    def _years(cls, value):
        """근거 목록에서 형식이 맞는 것만 남긴다(하나가 틀려도 판단 전체를 버리지 않는다. 남지 않은 연도는 검사가 버린다)."""
        if not isinstance(value, list):
            return []
        kept = []
        for item in value:
            try:
                kept.append(YearBasis.model_validate(item))
            except ValidationError:
                continue
        return kept


class QueriesPartsStep(QueriesStep):
    """T3-73: 지표가 둘 이상인 질문은 지표마다 검색 문장을 하나씩 더 낸다(search_parts). 지표가 하나면 null."""

    search_parts: list[str] | None = Field(
        default=None, description="지표가 둘 이상일 때만: 지표마다 표 검색용 한 문장씩(2~3개). 지표가 하나면 null")

    @field_validator("search_parts", mode="before")
    @classmethod
    def _parts(cls, value):
        """목록이 아니거나 빈 값이면 null로 본다(판단 전체를 버리지 않는다)."""
        if not isinstance(value, list):
            return None
        kept = [v.strip() for v in value if isinstance(v, str) and v.strip()]
        return kept or None


PARTS_TASK = (
    "\nsearch_parts (지표별 검색용): 지표가 둘 이상인 복합 질문일 때만 쓴다. 지표마다 search_query와 같은 형식의 문장을 "
    "하나씩 만든다. 각 문장에는 그 지표와, 질문의 연도 · 지역 · 그 지표에 걸린 조건만 넣는다. 다른 지표의 이름은 넣지 않는다. "
    "지표가 하나뿐이면 null로 둔다.\n"
    "예: \"2022년 서울 혼인 건수가 이혼 건수의 몇 배야?\" → "
    "\"search_parts\": [\"2022년 서울 혼인 건수\", \"2022년 서울 이혼 건수\"]\n"
    "예: \"2020년 부산이랑 대구 중 65세 이상 인구가 어디가 더 많아?\" → \"search_parts\": null (지표가 하나)")


class SufficiencyStep(BaseModel):
    thought: str = Field(description="판단 근거 한 줄")
    action: Literal["sufficient", "retry"] = Field(
        description="sufficient: 지표가 분명해서 통계표 색인에서 표를 찾아 답할 수 있음 · retry: 지표가 불분명해 다시 써야 함")
    missing: list[Slot] = Field(default_factory=list, description="retry일 때 빠진 것: 지표, 지역, 기간 중")

    _missing = field_validator("missing", mode="before")(lambda cls, v: _slots(v))


class PlanStep(BaseModel):
    thought: str = Field(description="판단 근거 한 줄")
    route: Literal["single", "multi_table", "decompose"] = Field(
        description="single: 표 하나로 답함 · multi_table: 질문 하나에 서로 다른 표 2~3개의 값을 함께 읽어야 함 · "
                    "decompose: 따로 답할 질문이 둘 이상")
    tables: list[int] = Field(default_factory=list,
                              description="multi_table일 때만: 함께 읽을 후보 표 번호 2~3개(지표마다 하나). 아니면 []")

    @field_validator("tables", mode="before")
    @classmethod
    def _tables(cls, v):
        return [] if v is None else v


class KeyFactStep(BaseModel):
    kind: str = Field(default="", description="질문 유형 하나: 비교 | 배수 | 우열 | 순위 | 증감 | 비중 | 집계 | 추이 | 단일 | 나열")
    thought: str = Field(default="", description="판단 근거 한 줄")
    fact: int = Field(description="그 유형의 규칙으로 고른 번호(목록의 [번호]). 고를 수 없으면 0")


# T3-132: "질문이 묻는 값 하나"만으로는 "비교해줘"에서 한쪽 값을 골랐다. 질문 유형을 먼저 정하고 유형별 규칙으로 고른다.
KEY_FACT_TASK = (
    "통계 답변 화면에 가장 크게 보일 숫자(핵심 수치) 하나를 고른다. 답 문장이 인용한 숫자 목록([번호] 설명 값)이 주어진다. "
    "먼저 질문이 어느 유형인지 kind에 쓰고, 그 유형의 규칙으로 번호 하나를 fact에 쓴다.\n"
    "질문 유형과 고르는 값:\n"
    "- 비교: 둘 이상의 대상이나 시점을 견준다(\"비교해줘\", \"차이는\", \"얼마나 더 많아\"). → 차이. 차이가 목록에 없으면 배수나 증감률. "
    "비교한 한쪽의 값은 고르지 않는다.\n"
    "- 배수: \"몇 배\". → 배수.\n"
    "- 우열: 어느 쪽인지 묻는다(\"어디가 더 많아\", \"누가 더 높아\"). → 이긴 쪽의 값. 차이가 아니다.\n"
    "- 순위: \"가장 많은 곳\", \"1위\", \"최저\". → 물은 순위에 든 곳의 값. 여러 순위를 물으면 첫째.\n"
    "- 증감: \"얼마나 늘었어\", \"전년 대비\". → 변화량. \"몇 %\", \"증감률\", \"증가율\"을 물으면 증감률.\n"
    "- 비중: \"비율\", \"차지하는\", \"전체의 몇 %\". → 비중(%). 분자나 분모가 아니다.\n"
    "- 집계: \"합계\", \"합치면\", \"평균\". → 합계나 평균. 더한 낱개 값이 아니다.\n"
    "- 추이: \"추이\", \"변화\", \"흐름\". → 전체 기간의 증감률이나 변화량. 목록에 없으면 가장 최근 시점의 값.\n"
    "- 단일: 한 대상 · 한 시점의 값을 묻는다. → 그 값. 답이 덧붙인 전년 값이나 차이는 고르지 않는다. "
    "\"작년\", \"지난해\", \"재작년\"은 시점일 뿐이다: 질문에 \"보다\", \"대비\", \"늘었\", \"줄었\" 같은 말이 없으면 "
    "(목록에 있어도) 증감이 아니라 단일이다.\n"
    "- 나열: 여러 값을 하나씩 알려 달라고 한다(\"각각\", \"시도별로\"). → 하나를 대표로 고를 수 없으므로 0.\n"
    "유형이 겹치면 질문이 직접 말한 계산(몇 배 · 비율 · 합계 · 증감)이 먼저다. 우열과 차이를 함께 물으면(\"어디가 얼마나 더 많아\") 비교다.\n"
    "지킬 것:\n"
    "- 목록에 있는 번호만 쓴다. 숫자나 문장을 새로 만들거나 고치거나 직접 계산하지 않는다.\n"
    "- 질문이 묻는 값이 목록에 없거나 확실하지 않으면 fact는 0이다. 억지로 고르지 않는다.\n"
    "예시:\n"
    "질문: 2021년 가 지역과 나 지역의 도서관 수를 비교해줘\n"
    "[1] 2021년 가 지역과 나 지역의 도서관 수는 각각 52개 [2] 47개 [3] 가 지역이 더 많으며 그 차이는 5개 (계산) [4] 나 지역의 약 1.11배 (계산)\n"
    "{\"kind\": \"비교\", \"thought\": \"두 지역을 견줌 → 차이\", \"fact\": 3}\n"
    "질문: 가 지역과 나 지역 중 도서관이 어디가 더 많아?\n"
    "[1] 가 지역 52개 [2] 나 지역 47개 [3] 차이 5개 (계산)\n"
    "{\"kind\": \"우열\", \"thought\": \"더 많은 쪽인 가 지역의 값\", \"fact\": 1}\n"
    "질문: 2021년 등록 차량은 2016년의 몇 배야?\n"
    "[1] 2016년 1,200대 [2] 2021년 1,800대 [3] 2016년의 1.5배 (계산)\n"
    "{\"kind\": \"배수\", \"thought\": \"몇 배인지 물음\", \"fact\": 3}\n"
    "질문: 2021년 도서관 수는 전년보다 얼마나 늘었어?\n"
    "[1] 2021년 도서관 수는 전년보다 30개 (계산) [2] 2.5% (계산) [3] 늘어난 1,230개\n"
    "{\"kind\": \"증감\", \"thought\": \"늘어난 양\", \"fact\": 1}\n"
    "질문: 전체 도서관 중 공립 도서관의 비율은?\n"
    "[1] 공립 도서관 300개 [2] 전체 도서관 1,200개 [3] 공립이 차지하는 비중은 25% (계산)\n"
    "{\"kind\": \"비중\", \"thought\": \"비중을 물음\", \"fact\": 3}\n"
    "질문: 작년 도서관 수 얼마야?\n"
    "[1] 작년 도서관 수는 1,230개 [2] 재작년 1,200개 [3] 보다 30개 (계산)\n"
    "{\"kind\": \"단일\", \"thought\": \"작년 한 시점의 값, 전년 대비는 답이 덧붙인 말\", \"fact\": 1}\n"
    "질문: 가, 나, 다 지역의 도서관 수를 각각 알려줘\n"
    "[1] 가 지역 52개 [2] 나 지역 47개 [3] 다 지역 60개\n"
    "{\"kind\": \"나열\", \"thought\": \"대표 값 없음\", \"fact\": 0}")


def parse_step(text: str, model: type[BaseModel]) -> BaseModel:
    """응답의 첫 JSON 객체를 model로 검증한다(context.parse_llm_reading과 같은 방식). 실패하면 ValueError."""
    start = text.find("{")
    if start < 0:
        raise ValueError(f"no JSON in reply: {text[:80]!r}")
    data, _ = json.JSONDecoder().raw_decode(text, start)
    try:
        return model.model_validate(data)
    except ValidationError as error:
        raise ValueError(str(error)) from error


def _schema(model: type[BaseModel]) -> str:
    return "\n".join(f"- {name}: {f.description}" for name, f in model.model_fields.items())


def role() -> str:
    """공통 시스템 문장. 올해 연도는 매 호출 코드가 넣는다 (Qwen이 학습 시점을 현재로 알고 2025년을 미래로 본 실측, 2026-11-24)."""
    return (f"너는 국가데이터처(KOSIS) 통계표 검색 챗봇의 판단 단계다. 올해는 {date.today().year}년이다. "
            "색인에는 인구·출생·사망·혼인·가구·고용·물가·소득 등 국가 통계표가 있고, 장래인구추계처럼 먼 미래 연도"
            "(예: 2070년대)의 추계·전망 표와 시나리오(고위·중위·저위 등)도 있다. "
            "통계 용어·분류명이 낯설어도 오타나 없는 말로 보지 마라(KOSIS 표 이름·항목은 전문 용어가 많다). "
            "지역 이름도 고쳐 쓰지 마라(지역 오타는 이해 단계가 사용자에게 되묻는다). "
            "숫자를 만들거나 질문에 없는 지역·연도·지표를 덧붙이지 마라. "
            "다른 말 없이 JSON 객체 한 줄로만 답하라. 키:\n")


class Judge:
    """Qwen(OpenAI 호환 chat model) 위의 단계 판단. 메서드마다 호출 1회, JSON 한 줄로 받아 코드가 검증한다.

    with_structured_output·tool calling을 쓰지 않는 이유: 경량화 Qwen 서버에서 tool calling이 켜져 있는지 확인되지
    않았고, T3-27에서 같은 이유로 JSON 한 줄 방식을 택했다(context.make_llm_reader).
    """

    def __init__(self, chat_model):
        self.chat_model = chat_model

    def _ask(self, model: type[BaseModel], task: str, human: str) -> BaseModel:
        reply = self.chat_model.invoke([("system", role() + _schema(model) + "\n\n" + task), ("human", human)])
        return parse_step(str(reply.content), model)

    def understand(self, question: str, previous: str | None) -> UnderstandStep:
        # T3-69: 8B가 "KOSIS에 없을 것 같다"며 clarify를 고르고 missing을 설명 문장으로 주던 것을 막는다(e2e 120 되묻기 43, 골든 6).
        # 지표의 뜻·clarify 조건·missing 형식을 못박고 예시 두 개를 둔다. 같은 120문항 시뮬레이션에서 되묻기 43 → 0
        human = (f"직전 질문: {previous}\n" if previous else "") + f"이번 질문: {question}"
        return self._ask(UnderstandStep, UNDERSTAND_TASK, human)

    def understand_turn(self, question: str, history: list[str], previous: str | None,
                        previous_result: str | None = None) -> TurnStep:
        """T3-108 joint: 이전 질문들 + 이번 질문 → 행동과 이어 묻기 해석을 한 번에. question은 상대 연도를 코드가 이미 바꾼
        문장이다(context.absolute_year). 결과는 classify가 코드로 검사한다(verify_reading · region_gap)."""
        return self._ask(TurnStep, UNDERSTAND_TASK + JOINT_TASK, joint_human(question, history, previous, previous_result))

    def rewrite(self, source: str, feedback: str | None) -> RewriteStep:
        task = ("주어진 문장들을 통계표 검색에 쓸 한 문장 질문으로 다시 쓴다. 되묻기 답이 있으면 원래 질문에 그 답을 채워 넣는다. "
                "주어진 문장에 없는 낱말·숫자·지역은 쓰지 마라.")
        human = source + (f"\n이전 시도의 문제: {feedback}" if feedback else "")
        return self._ask(RewriteStep, task, human)

    def rewrite_queries(self, question: str, today: date, previous: str | None = None,
                        parts: bool = False) -> QueriesStep:
        """T3-72: 검색용 문장(search_query)을 만든다(T3-113: 계산용 문장은 만들지 않는다 — 실전 1이 고른 표의 이름으로
        다시 쓴다). 표 이름은 입력에 주지 않는다(KOS-192: 후보 표 이름을 주면 그 이름을 베껴 틀린 형제 표로 끌렸다).
        결과는 queries.broken이 검사하고, 걸린 이유는 기록만 한다(T3-113).
        previous = 직전 질문(멀티턴). 이어 묻는 말이면 직전 질문에서 빠진 것을 채워 혼자서도 뜻이 통하는 문장으로 쓴다.
        지표가 둘 이상인 복합 질문(여러 표의 값을 연산)은 지표를 모두 남긴다."""
        y = today.year
        task = (
            "사용자 질문 하나를 표 검색용 한 문장으로 다시 쓴다. 먼저 thought에 지표(무엇을 세는지) · 지역 · 기간 · 조건(연령·성별·분류·제외·범위)을 "
            "차례로 뽑아 적고, 그것으로 문장을 조립한다.\n"
            "- 직전 질문이 있으면 먼저 이번 질문이 그것을 이어 묻는 말인지 본다(\"부산은?\", \"그럼 여자는?\", \"2020년은?\"). "
            "이어 묻는 말이면 이번 질문에 없는 지표 · 지역 · 기간 · 조건을 직전 질문에서 가져와 채우고, 이번 질문이 바꾼 것은 "
            "이번 질문 것으로 쓴다. 새 주제면 직전 질문은 무시한다.\n"
            "- 지표가 둘 이상이면(복합 질문: 서로 다른 통계의 값을 더하거나 빼거나 나누거나 비교) thought에 지표를 모두 적고 "
            "지표 사이의 연산을 적는다. 지표를 하나로 줄이거나 질문을 나누지 않는다.\n"
            "공통 규칙:\n"
            "- 질문에 있는 숫자 · 연도 · 지역 · 조건은 하나도 빼지 않는다. 질문에 없는 숫자 · 연도 · 지역 · 조건 · 지표는 덧붙이지 않는다.\n"
            f"- 오늘 기준 상대 시점만 연도로 바꾼다: 올해 → {y}년, 작년·지난해 → {y - 1}년, 재작년 → {y - 2}년, 내년 → {y + 1}년, "
            f"(\"그\" 없는) N년 전 → {y}에서 N을 뺀 연도. 이어 묻는 말이어도 이 말들은 오늘 기준이다. "
            "두 자리 연도는 네 자리로 쓴다(95년 → 1995년, 05년 → 2005년).\n"
            "- \"작년 대비\", \"작년에 비해\", \"작년과 비교\", \"전년 대비\", \"전년보다\"처럼 비교 기준으로 쓰인 말과 \"최근\", \"요즘\", \"지금까지\", \"현재까지\"는 "
            "연도로 바꾸지 않고 그대로 둔다(끝 시점은 표의 최신 시점이다).\n"
            "- 질문에 숫자로 쓴 연도(X) 하나와 비교 말만 있고 다른 쪽 시점이 없으면(\"2008년에 비해 늘었어\", \"2010년 대비\", "
            "\"2000년보다\") 다른 쪽은 표의 최신 시점이다. 연도를 지어 넣지 말고 \"X년 이후\"로 쓴다. "
            "\"작년 대비\" 같은 상대 시점 비교는 이 규칙이 아니다(위 규칙대로 그대로 둔다).\n"
            "- 전년 · 전년도 · 그 전해 · 이듬해 · 다음 해 · \"그 N년 전/뒤\" · \"N년 뒤/후\" · 같은 해 · 그해는 오늘이 아니라 "
            "원문이나 직전 질문의 연도가 기준이다(기준 연도가 없으면 바꾸지 않고 그대로 둔다).\n"
            "- 질문의 말이 원문이나 직전 질문의 연도를 기준으로 시점을 옮기면(\"한 살 어린\", \"3년 뒤\", \"그 이듬해\") 그 연도를 "
            "계산해 쓰고, years에 연도마다 {\"year\": 새 연도, \"base\": 기준 연도가 든 말 그대로, \"phrase\": 옮긴 질문의 말 그대로}를 "
            "적는다. 나이로 옮기면 출생연도는 반대로 움직인다(N살 어리면 N년 늦게, N살 많으면 N년 일찍 태어남). "
            "오늘 기준 상대 시점(올해·작년·N년 전)과 두 자리 연도는 years에 적지 않는다. 새 연도가 없으면 years는 [].\n"
            "- 지역 이름은 질문에 쓰인 그대로 둔다(고쳐 쓰지 않는다). 고칠 것이 없으면 search_query는 null로 둔다.\n"
            "search_query (표 검색용): 조사 없이 낱말을 나열한 한 문장, 명사로 끝낸다. 순서는 "
            "\"연도 + 지역(또는 시도별·시군구별) + 조건 + 지표\". 인사말 · 부탁하는 말 · 군말은 뺀다. "
            "지표는 분명한 통계 용어가 있을 때만 그 말로 바꾼다(아기 수 → 출생아 수). "
            "복합 질문이면 지표를 모두 나열한다.\n"
            f"예 (올해가 {y}년일 때):\n"
            "질문: 작년에 서울에서 태어난 아기가 몇 명이야?\n"
            f"{{\"thought\": \"지표 출생아 수, 지역 서울, 기간 작년={y - 1}년\", \"search_query\": \"{y - 1}년 서울 출생아 수\"}}\n"
            "질문: 2020년에 부산이랑 대구 중 65세 이상 인구가 어디가 더 많아?\n"
            "{\"thought\": \"지표 인구, 지역 부산·대구, 기간 2020년, 조건 65세 이상, 비교\", "
            "\"search_query\": \"2020년 부산 대구 65세 이상 인구\"}\n"
            "질문: 재작년 시군구별로 전세 사는 가구 수 좀 알려줄래\n"
            f"{{\"thought\": \"지표 가구 수, 지역 시군구별, 기간 재작년={y - 2}년, 조건 전세\", "
            f"\"search_query\": \"{y - 2}년 시군구별 전세 가구 수\"}}\n"
            "질문: 2022년 서울 혼인 건수가 이혼 건수의 몇 배야?\n"
            "{\"thought\": \"지표 둘: 혼인 건수, 이혼 건수. 지역 서울, 기간 2022년, 연산 혼인÷이혼\", "
            "\"search_query\": \"2022년 서울 혼인 건수 이혼 건수\"}\n"
            "질문: 2010년에 비해 부산 사망자 수 얼마나 늘었어?\n"
            "{\"thought\": \"지표 사망자 수, 지역 부산, 기간 2010년과 표의 최신 시점(끝 연도는 말하지 않음), 증감\", "
            "\"search_query\": \"2010년 이후 부산 사망자 수\"}\n"
            "직전 질문: 2020년 서울 65세 이상 인구\n질문: 부산은?\n"
            "{\"thought\": \"이어 묻는 말. 지역만 부산으로 바뀜. 지표 인구, 기간 2020년, 조건 65세 이상은 직전 질문에서\", "
            "\"search_query\": \"2020년 부산 65세 이상 인구\"}\n"
            "직전 질문: 2015년 대구 혼인 건수\n질문: 그 2년 뒤는?\n"
            "{\"thought\": \"이어 묻는 말. 기간만 2015년에서 2년 뒤=2017년. 지표 혼인 건수, 지역 대구는 직전 질문에서\", "
            "\"search_query\": \"2017년 대구 혼인 건수\", "
            "\"years\": [{\"year\": 2017, \"base\": \"2015년\", \"phrase\": \"2년 뒤\"}]}\n"
            "질문: 2015년 경기도 여자 미혼 인구\n"
            "{\"thought\": \"이미 검색에 쓸 수 있는 문장\", \"search_query\": null}")
        # 직전 질문이 없을 때도 "없음"을 적는다. 빼면 27B가 마지막 예시 질문을 직전 질문으로 읽었다(관리자 사례 9df885ce…)
        human = f"오늘: {today.isoformat()}\n직전 질문: {previous or '없음'}\n질문: {question}"
        if parts:  # T3-73: 지표별 검색 문장도 같이 받는다. parts=False면 프롬프트와 출력 계약이 이전과 글자까지 같다
            return self._ask(QueriesPartsStep, task + PARTS_TASK, human)
        return self._ask(QueriesStep, task, human)

    def sufficiency(self, question: str) -> SufficiencyStep:
        task = "이 질문 하나로 통계표를 찾아 답할 수 있는지 판단한다. 지역·기간이 없어도 지표가 분명하면 sufficient다(최신값으로 답함)."
        return self._ask(SufficiencyStep, task, f"질문: {question}")

    def plan(self, question: str, cards: list[str]) -> PlanStep:
        """T3-102 표 계획: 질문 + 1차 리랭커 상위 표 카드(번호 순) → 표가 몇 개 필요한가. 표 번호만 고르고 키·문장은 쓰지 않는다."""
        task = ("질문과 검색이 찾은 후보 통계표(번호와 표 카드)를 보고, 답하는 데 표가 몇 개 필요한지 고른다.\n"
                "- single: 표 하나로 답한다. 지표가 하나이거나, 같은 지표를 지역·연도·항목·성별끼리 비교하거나, "
                "질문의 지표가 모두 한 표에 있으면 single이다.\n"
                "- multi_table: 질문 하나에 답하려면 서로 다른 표 2~3개의 값을 함께 읽어야 한다(다른 표에 있는 두 지표의 "
                "차이·비율·합·몇 배·비교, 실적 표와 전망 표를 함께). tables에 지표마다 가장 맞는 후보 번호를 하나씩 쓴다.\n"
                "- decompose: 서로 따로 답할 질문이 둘 이상이다(\"A는 얼마고, B는 얼마야?\"). 값끼리 계산하지 않는다.\n"
                "후보에 맞는 표가 없어 보여도 single을 고른다(없으면 다음 검색 단계가 거절한다). 애매하면 single.\n"
                "예: \"2024년 서울 출생아 수와 사망자 수 차이\", 후보 [1] 출생아 수(시도) [2] 사망자 수(시도) → "
                "{\"thought\": \"두 지표가 다른 표에 있고 차이를 계산\", \"route\": \"multi_table\", \"tables\": [1, 2]}\n"
                "예: \"2023년 부산과 대구 혼인 건수 비교\" → {\"thought\": \"같은 지표의 지역 비교\", \"route\": \"single\", \"tables\": []}\n"
                "예: \"2024년 경기도 인구는 몇 명이고, 2023년 전국 고용률은 얼마야?\" → "
                "{\"thought\": \"따로 답할 질문 둘\", \"route\": \"decompose\", \"tables\": []}")
        shown = "\n\n".join(f"[{i}] {card}" for i, card in enumerate(cards, 1))
        return self._ask(PlanStep, task, f"질문: {question}\n\n후보 통계표:\n{shown}")

    def key_fact(self, question: str, cards: list[str]) -> KeyFactStep:
        """12/3 핵심 수치(QA): 답이 인용한 숫자들(번호 순 카드) 가운데 질문 유형에 맞는 값 하나의 번호를 고른다(T3-132).
        숫자를 쓰거나 고치지 않는다. 결과는 화면의 핵심 수치로만 쓰인다(답 문장·계산은 그대로)."""
        shown = "\n".join(f"[{i}] {card}" for i, card in enumerate(cards, 1))
        return self._ask(KeyFactStep, KEY_FACT_TASK, f"질문: {question}\n\n답이 인용한 숫자:\n{shown}")


def safe(call: Callable[[], BaseModel]) -> BaseModel | None:
    """LLM 판단 한 번. 장애·형식 오류면 None(호출한 쪽이 규칙 결과로 돌아간다)."""
    try:
        return call()
    except Exception:  # noqa: BLE001 - 판단 단계 장애는 규칙 경로로 대신한다(턴을 끊지 않음)
        return None


def grounded(text: str, sources: str, parse: Callable[[str], ParsedQuery]) -> bool:
    """재작성 문장이 sources에 있는 숫자·시도·낱말만으로 만들어졌는가 (context.verify_reading과 같은 검사)."""
    if not text.strip() or not _numbers(text) <= _numbers(sources):
        return False
    if not set(parse(text).regions) <= set(parse(sources).regions):
        return False
    for alias in REGION_ALIASES:
        text = text.replace(alias, " ")
    return not _new_words(text, sources)
