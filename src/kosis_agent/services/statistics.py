"""summarize_stat 툴: 실전 1 수치 요약 모듈(kosis_chat.api.summarize_stat_run)을 LangChain 툴로 감싼다 (T3-23).

숫자는 실전 1의 코드(pandas)가 계산하고, 답 문장도 실전 1이 숫자 검증(verify)을 통과시킨 StatAnswer.text를 쓴다.
이 툴은 숫자나 문장을 새로 만들지 않는다. 유일한 예외는 표 키가 tables.csv에 없을 때의 거절 문장이며, 이것도
코드에 고정된 문장이다(LLM 아님).

툴 계약 (evals/evaluators/agent.py가 읽는 형태):
- 인자: question, table_key (필수) + period_start, period_end, regions, dimensions (선택).
  - table_key: 하네스의 state_key()가 args["table_key"]로 "이 턴이 어떤 표에서 끝났는지"를 읽는다.
  - 선택 인자 4개: 이 질문을 어떤 조건(기간·시도·분류)으로 물었는지. 이름은 하네스 채점 필드(evals/schemas.ARG_FIELDS),
    L2 라벨(evals/schemas.QueryItem), 실전 2 질의 해석 결과(kosis_rag.parse.schemas.ParsedQuery)와 같다.
    그래서 실전 2 parse_query의 결과를 그대로 넣을 수 있고, 하네스가 L2와 같은 규칙(field_correct)으로 채점한다.
    실전 1은 조건을 질문 문장에서 직접 읽으므로 이 값을 실전 1에 넘기지 않는다(summarize_stat_run에 그런 인자가 없음).
    즉 "에이전트가 이 조건으로 물었다"는 기록이자 파라미터 정확도의 채점 대상이다.
  - table_keys (선택, T3-61): 2차 리랭커가 "함께 읽어야 한다"고 판단한 표 2~3개. 있으면 실전 1 summarize_stats_run
    (T1-30)으로 한 번에 묻는다. table_key는 그 첫 표라서 하네스가 읽는 상태 키는 그대로다.
- content: StatAnswer JSON. 하네스의 stat_answer()가 이것을 StatAnswer로 검증해 L3 채점기에 넣고, refused()가
  outcome == "refused"로 거절을 읽는다.
- artifact: StatOutput 객체(StatAnswer + ChartSpec + spans). 노드가 꺼내 차트와 span을 쓴다.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from langchain_core.tools import BaseTool, tool

from kosis_agent.graph.answer_checks import apply_checks, check_span, shape_fallback, shape_gap
from kosis_agent.runtime import stream_writer, without_checkpointer
from kosis_agent.services.parquet_repository import table_names
from kosis_ai.schemas import Refusal, StatAnswer
from kosis_chat.api import summarize_stat_run, summarize_stats_run
from kosis_chat.schemas.io import StatOutput
from kosis_chat.schemas.resources import LLMConfig as StatLLMConfig
from kosis_chat.schemas.resources import PlanPolicy

# 표 키가 tables.csv에 없을 때 사용자에게 보여 줄 문장 (코드 고정 문장, LLM 아님)
NOT_IN_CATALOG_TEXT = "찾은 통계표의 원자료를 열 수 없어 답할 수 없어요. 다른 표현으로 다시 물어봐 주세요."


def not_in_catalog(error: LookupError) -> StatOutput:
    """실전 1이 표를 열지 못했을 때(LookupError)의 거절 답.

    리팩토링 전에는 이 경우가 SSE `error` 이벤트로 끝났다. 이제는 거절(outcome "refused")로 바꿔서
    하네스가 거절로 채점하고, 대화도 끊기지 않게 한다(plans/T3-23.md "동작 변경 1건").
    reason은 실전 1의 RefusalReason 중 가장 가까운 out_of_scope(제공된 표 범위 밖)를 쓴다.
    """
    refusal = Refusal(reason="out_of_scope", message=NOT_IN_CATALOG_TEXT, available=None)
    answer = StatAnswer(outcome="refused", text=NOT_IN_CATALOG_TEXT, refusal=refusal)
    return StatOutput(answer=answer, chart=None, spans=[{"name": "table_lookup", "status": "error",
                                                         "error": f"{type(error).__name__}: {error}"}])


# 생성 중 화면에 보이는 조건 (T3-105): 실전 2 규칙이 질문에서 읽은 것. 숫자 값은 없다(값은 result에서만).
READING_FIELDS = ("years", "period_start", "period_end", "regions", "recent", "dimensions")


def reading_event(keys: list[str], parsed: Any, *, retry: bool) -> dict[str, Any]:
    """SSE `reading` 이벤트 내용: 실전 1에 지금 넘기는 표(이름)와 그 질문을 읽은 조건 (T3-105, docs/service/api.md 2).

    In: keys = summarize_stat에 넘기는 표 키(첫 표 = table_key); parsed = 같은 질문의 ParsedQuery;
        retry = 이 턴에서 실전 1을 이미 한 번 불렀고 다른 표로 다시 묻는 중.
    Out: {"tables": [{key, survey_name, table_name}], years, period_start, period_end, regions, recent, dimensions, retry}.
    확정 출처가 아니다: 실전 1이 거절하면 다른 표로 다시 묻거나(retry) 거절로 끝난다. 확정 출처는 result에만 있다."""
    return {"tables": table_names(keys), **{f: getattr(parsed, f) for f in READING_FIELDS}, "retry": retry}


def make_summarize_stat_tool(stat_llm: StatLLMConfig, *, retry_interval: float = 0.0,
                             summarize: Callable[..., StatOutput] = summarize_stat_run,
                             summarize_many: Callable[..., StatOutput] = summarize_stats_run,
                             policy: PlanPolicy | None = None, region_check: bool = False,
                             calc_kinds: tuple[str, ...] = (), sigungu: dict[str, list[str]] | None = None,
                             regions_of: Callable[[str], set[str] | None] | None = None,
                             shape_check: bool = False) -> BaseTool:
    """실전 1을 감싼 summarize_stat 툴을 만든다.

    In: stat_llm = 실전 1의 LLMConfig (실전 2와 다른 클래스); retry_interval = HCX 429 때 두 번째 호출 전 대기 초;
        summarize = 실전 1 summarize_stat_run (테스트에서는 가짜);
        summarize_many = 실전 1 summarize_stats_run (T3-61: 표 2~3개를 함께 읽는 질문, 테스트에서는 가짜);
        policy = 실전 1 PlanPolicy (T1-34: 계획 신뢰 등급·fallback·계획 프롬프트 순서·계획용 모델). None이면 실전 1에 넘기지
        않아 이전과 같게 동작한다(backend/app/config.stat_policy가 STAT_* 값으로 만듦).
        region_check·calc_kinds (T3-109, 기본 꺼짐): 실전 1 답 직후 코드 검사(graph/answer_checks.py). region_check =
        질문 시도(regions 인자)와 답이 읽은 칸 지역 대조(어긋나면 거절); calc_kinds =
        계획이 담지 못하는 계산 종류(count·streak 등)를 물었는데 답했으면 거절 + 안내. 걸리면 답·차트를 바꾸고
        spans에 answer_check 기록을 붙인다. 둘 다 꺼져 있으면 기존과 같다.
        sigungu = 시군구 → 시도 사전(지역 라벨 읽기); regions_of = 표 키 → 표가 가진 시도(없으면 지역 대조를 하지 않음).
        shape_check (T3-110 C, 기본 꺼짐, AGENT_SHAPE_CHECK): 답 꼴 검사(answer_checks.shape_gap). 어긋나면 실전 1을
        single_mode=chain으로 한 번 더 부르고(한 표 질문만), 그래도 어긋나면 부분 답 안내 또는 거절(shape_fallback).
    Out: summarize_stat 툴. 실행이 끝나면 ("stat", {"seconds", "key", "spans"}) 이벤트를 stream writer로 내보낸다
        (리팩토링 전 stat_agent 노드가 내던 것과 같은 이름·내용).
    Errors: LookupError(표 키가 tables.csv에 없음)만 거절 답으로 바꾼다. LLMKeyMissing·RuntimeError(키 없음·모델
        호출 실패)는 장애라서 그대로 올려 SSE `error`로 끝낸다.
    """

    @tool("summarize_stat", response_format="content_and_artifact")
    def summarize_stat(question: str, table_key: str, period_start: str | None = None, period_end: str | None = None,
                       regions: list[str] | None = None, dimensions: list[str] | None = None,
                       table_keys: list[str] | None = None,
                       asked_question: str | None = None) -> tuple[dict, StatOutput]:
        """search_tables가 찾은 표 하나(table_key = picked의 key, 예: 101_DT_1B8000H)로 질문에 답한다.
        숫자는 코드가 원자료에서 계산한다. 답(answered), 거절(refused, 이유 포함), 되묻기(clarify) 중 하나를 돌려준다.
        period_start·period_end는 질문의 기간("YYYY" 또는 "YYYYMM"), regions는 시도 공식 이름(예: "서울특별시"),
        dimensions는 분류(예: "성", "연령")다. 질문에 없으면 비워 둔다.
        table_keys는 질문 하나에 표 여러 개를 함께 읽어야 할 때만 2~3개를 넣는다(첫 표 = table_key). 그때 숫자와 표
        사이 계산(단위 환산 포함)도 코드가 하고, 답의 출처는 표 전부다.
        asked_question은 question을 계산용으로 다시 쓴 경우의 사용자 쪽 문장이다(답 검수용, 없으면 비워 둔다)."""
        # 선택 인자 4개는 기록·채점용이다. 실전 1은 question에서 조건을 직접 읽는다(모듈 docstring 참고).
        # regions만 T3-109 답 직후 지역 대조에 쓴다(켜져 있을 때).
        del period_start, period_end, dimensions
        keys = list(dict.fromkeys(table_keys or []))
        many = len(keys) >= 2
        if many and keys[0] != table_key:
            raise ValueError(f"table_keys must start with table_key: {table_key} vs {keys}")
        extra = {"policy": policy} if policy is not None else {}
        started = time.perf_counter()

        def run(extra: dict, question: str = question) -> StatOutput:
            try:
                with without_checkpointer():  # 실전 1 StatState를 대화 체크포인트에 쌓지 않는다 (runtime.py 참고)
                    if many:  # T3-61: 실전 1 T1-30 다중 표 경로 (표마다 select, 표 사이 계산은 실전 1 코드)
                        return summarize_many(question, keys, llm=stat_llm, retry_interval=retry_interval, **extra)
                    return summarize(question, table_key, llm=stat_llm, retry_interval=retry_interval, **extra)
            except LookupError as error:
                return not_in_catalog(error)

        try:
            stat = run(extra)
        except RuntimeError as error:
            # T3-110: 실전 1 LLM 입력 초과(QA55 M2-1: 시도별 나열 + 시도×연령 각세 표)는 장애가 아니라 질문·표 크기 문제다.
            # 사용자 쪽 문장으로, 시도별 나열(ask_shape)을 끄고 한 번 더 묻는다(나열 전 동작 = 전국 값). 그래도 넘치면 올린다.
            if "input_too_long" not in str(error):
                raise
            narrow = policy.model_copy(update={"ask_shape": "off"}) if policy is not None else None
            stat = run({"policy": narrow} if narrow is not None else {}, asked_question or question)
        if shape_check:
            stat = reshaped(stat, asked_question or question, many, run)
        if region_check or calc_kinds:
            stat = checked(stat, question, regions, keys or [table_key], (time.perf_counter() - started) * 1000)
        writer = stream_writer()
        if writer:
            label = "+".join(keys) if many else table_key
            writer(("stat", {"seconds": time.perf_counter() - started, "key": label, "spans": stat.spans}))
        return stat.answer.model_dump(mode="json"), stat

    def reshaped(stat: StatOutput, question: str, many: bool, run: Callable[[dict], StatOutput]) -> StatOutput:
        """T3-110 C: 답 꼴 검사 → chain으로 1회 다시 → 그래도 어긋나면 부분 답·거절. 각 단계를 answer_check로 남긴다."""
        kind = shape_gap(question, stat.answer, sigungu)
        if kind is None:
            return stat
        spans = [*stat.spans, check_span({"kind": f"shape_{kind}", "retry": "chain"}, 0.0)]
        base = policy or PlanPolicy()
        if not many and base.single_mode != "chain":
            try:
                again = run({"policy": base.model_copy(update={"single_mode": "chain"})})
            except RuntimeError as error:  # 다시 묻기가 넘치면(input_too_long) 첫 답으로 안내·거절만 한다
                if "input_too_long" not in str(error):
                    raise
                again = stat
            spans += [] if again is stat else again.spans
            if again is not stat and again.answer.outcome == "answered":
                stat = again
                kind = shape_gap(question, stat.answer, sigungu)
                if kind is None:
                    return StatOutput(answer=stat.answer, chart=stat.chart, spans=spans)
        answer, record = shape_fallback(stat.answer, kind)
        chart = stat.chart if answer.outcome == "answered" else None
        return StatOutput(answer=answer, chart=chart, spans=[*spans, check_span(record, 0.0)])

    def checked(stat: StatOutput, question: str, regions: list[str] | None, keys: list[str],
                at_ms: float) -> StatOutput:
        """T3-109: 답 직후 검사. 걸리면 바뀐 답(거절, 차트 없음) + answer_check 단계 기록."""
        if stat.answer.outcome != "answered":  # 검사는 답함만 본다: 표 시도 조회(regions_of)도 하지 않는다
            return stat
        table_regions = None
        if region_check and regions_of is not None:
            found = [regions_of(k) for k in keys]
            table_regions = set().union(*[f for f in found if f]) if any(found) else None
        hit = apply_checks(question, regions, stat.answer, region_check=region_check, calc_kinds=calc_kinds,
                           sigungu=sigungu, table_regions=table_regions)
        if hit is None:
            return stat
        answer, record = hit
        return StatOutput(answer=answer, chart=None, spans=[*stat.spans, check_span(record, at_ms)])

    return summarize_stat
