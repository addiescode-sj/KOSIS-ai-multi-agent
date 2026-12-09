"""메인 그래프의 상태(AgentState)와 /chat/stream의 `result` 이벤트(ChatResult) (T3-23: graph.py에서 분리).

AgentState는 checkpointer가 thread_id별로 턴 사이에 이어 준다. 상태는 두 종류로 나뉜다.
- 대화 상태 (턴을 넘어 남음): messages, active_table(대화가 지금 보고 있는 표 = 다음 턴의 "그 표"), search(마지막 검색),
  active_multi(직전 답이 표가 다른 하위 질문들이었나, T3-101)
- 이번 턴 상태 (context 노드가 턴마다 비움): question, reused_table, attempts, stat, table_key, chart, outcome, degraded

큰 원자료(Parquet, 실전 1·2 내부 상태)는 여기에 두지 않는다. 실전 1·2 내부 상태는 runtime.without_checkpointer가
저장하지 않게 막는다.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import MessagesState
from pydantic import BaseModel, Field

from kosis_ai.schemas import ChartSpec, StatAnswer
from kosis_chat.schemas.io import StatOutput
from kosis_rag.schemas.io import SearchOutput, TableCandidate

# 한 턴이 끝나는 방식 4가지 (plans/langgraph-statistics-rag-architecture.md 9절의 종료 조건을 이 레포에 맞춘 것)
#   answered : 실전 1이 숫자로 답함
#   refused  : 검색 거절, 또는 실전 1이 표 불일치·질문 문제로 거절 (이유는 ChatResult.no_answer_reason)
#   clarify  : 실전 1이 되물음 (예: "어느 지역 기준인가요?")
#   failed   : 검색은 found인데 넘길 표가 하나도 없음 (실전 2 계약상 드묾)
Outcome = Literal["answered", "refused", "clarify", "failed"]
TOPIC_MAX = 5  # T3-108: topic_questions에 남기는 질문 수(판단 프롬프트 길이 제한)


def topic_of(state: dict) -> list[str]:
    """이번 주제의 질문들. T3-108 전 대화(키 없음)는 직전 확정 질문 하나로 본다."""
    if state.get("topic_questions"):
        return list(state["topic_questions"])
    return [state["active_question"]] if state.get("active_question") else []


def remember_topic(state: dict, update: dict) -> dict:
    """finalize의 결과(update)에 topic_questions 갱신을 더한다(T3-108 2-1 표 + 재검토 2 7번).
    즉답(template)·되묻기(outcome clarify)·차트만 턴은 바꾸지 않는다. 이어 묻기는 원문을 더하고, 새 질문은 [원문]으로 비운다.
    되묻기 답을 합친 턴은 원문(답 조각) 대신 합친 문장을 새 주제의 첫 질문으로 둔다."""
    if state.get("intent") == "template" or update.get("outcome") == "clarify" or state.get("chart_only"):
        return update
    entry = state.get("topic_entry") or state.get("question") or ""  # T3-114: 지역 되묻기 답("네")은 고친 질문으로
    if state.get("rewritten") and str(state.get("rewrite_source") or "").startswith("원래 질문"):
        entry = state.get("resolved_question") or entry
    if not entry:
        return update
    topic = [*topic_of(state), entry] if state.get("relation") == "follow_up" else [entry]
    return {**update, "topic_questions": topic[-TOPIC_MAX:]}


class SubFound(TypedDict, total=False):
    """T3-126: 하위 질문 검색 워커(sub_search)가 부모 state에 올리는 투영. SearchOutput 전체(Document 목록)는 싣지 않는다(P7)."""
    index: int  # 하위 질문 순서
    ref: str  # 턴 안 메모리 보관함 키 (SearchOutput·예외는 checkpoint에 싣지 않고 여기로)
    failed: bool  # 검색이 예외로 끝남
    route: str
    refusal_reason: str | None
    refusal_text: str | None
    key: str | None  # 실전 1에 넘길 첫 표 (route found일 때)
    together: list[str]  # 2차 리랭커가 함께 읽을 표 (T3-102)
    degraded: bool


class SubDone(TypedDict):
    """T3-126: 하위 질문 계산 워커(sub_answer)가 부모 state에 올리는 결과. StatOutput·예외는 보관함으로."""
    index: int
    ref: str
    result: dict  # sub_results 항목
    tried: list[dict]  # 이 하위 질문의 attempts


def add_or_reset(old: list | None, new: list | None) -> list | None:
    """T3-126 리듀서: 워커들이 같은 슈퍼스텝에 쓴 목록을 잇는다. None이면 비운다(턴 시작)."""
    return None if new is None else [*(old or []), *new]


class AgentState(MessagesState):
    """메인 그래프 상태. 필드 설명은 모듈 docstring의 두 분류를 따른다."""

    # 대화 상태
    active_table: str | None  # 대화가 보고 있는 표 키. 다음 턴 질문에 "그 표" 같은 지시어가 있으면 이 표를 다시 쓴다
    active_question: str | None  # active_table로 마지막에 물은 독립 질문. "부산은?" 같은 이월은 이 문장에 조건을 바꿔 끼운다 (T3-27)
    active_chart: ChartSpec | None  # 마지막 답의 차트 데이터. "그 표로 막대그래프"는 이것을 다시 그린다 (T3-27)
    # T3-101: 직전 답이 표가 다른 하위 질문 둘 이상(multi)이었나. 그러면 active_question은 원 질문 전체이고,
    # 이어 묻기는 직전 표(마지막 하위 질문의 표)를 바로 쓰지 않는다. 예전 대화에는 키가 없으므로 get(..., False)로 읽는다
    active_multi: bool
    # T3-123: 직전 multi 턴이 답한 하위 질문들 [{"question", "table_key"}] (하위 질문 순서). 다음 턴 이어 묻기가 그 하위 질문의
    # 지표를 이으면 검색 없이 그 표로 답한다. multi로 답하지 않은 턴은 None. 예전 대화에는 키가 없으므로 get으로 읽는다
    active_subs: list[dict] | None
    # T3-110: 직전 답의 핵심 값이 가리킨 시도 하나(parquet 셀 라벨). 다음 턴의 "거기"를 이 시도로 읽는다. 없으면 None
    active_place: str | None
    placed: bool  # T3-110: 이번 턴 "거기"를 직전 답의 시도로 바꾼 독립 문장으로 읽음 (재작성 단계가 그 문장을 쓴다)
    # T3-108: 이번 주제의 사용자 원문 질문들(오래된 순, 최대 TOPIC_MAX개). 새 질문이면 [이번 질문]으로 비우고, 이어 묻기면 더한다.
    # 즉답·되묻기·차트만 턴은 바꾸지 않는다(finalize). joint 모드(AGENT_UNDERSTAND=joint)의 understand 판단이 읽는다.
    # 예전 대화에는 키가 없으므로 topic_of(state)로 읽는다
    topic_questions: list[str]
    search: SearchOutput | None  # 마지막 검색 결과. 지시어로 표를 다시 쓴 턴에는 직전 턴 것이 그대로 남는다
    # 이번 턴 상태
    question: str  # 이번 턴 사용자 질문 (원문)
    resolved_question: str  # 실전 1에 넘긴 문장: 이월이면 직전 조건을 채운 독립 질문, 아니면 원문 (T3-27)
    interpreted_by: str  # 이번 턴을 누가 해석했나: rule | llm | none (graph/context.py Reading.by)
    chart_requested: bool  # 사용자가 이번 턴에 차트를 요청함 → make_chart 툴을 부른다 (T3-27)
    chart_type: str | None  # 요청한 종류 bar | line | pie | stacked (없으면 실전 1이 고른 종류)
    chart_only: bool  # 숫자는 그대로 두고 직전 답을 차트로만 다시 그림
    relation: str  # T3-108: 이번 턴이 이전 질문들을 잇는가 new | follow_up | chart_only (step_tools.relation_of, 코드 판정)
    chart_note: str | None  # 요청한 종류로 못 그렸거나 차트 데이터가 없을 때의 안내
    reused_table: bool  # True면 이번 턴은 검색을 건너뛰고 active_table로 답함
    carried_over: bool  # 이월 턴(질문을 다시 써서 직전 표에 물음). 직전 표가 못 답하면 다시 쓴 문장으로 검색한다
    fallback_searched: bool  # 이월 턴에서 그 검색을 이미 했는가 (한 번만)
    attempts: list[dict]  # 실전 1에 넘긴 표마다 {"key", "outcome", "reason"}, 시도 순서대로
    stat: StatOutput | None  # 이번 턴의 최종 실전 1 결과 = 마지막으로 시도한 표의 결과
    table_key: str | None  # stat을 만든 표 키 (tables.csv 키 "<org_id>_<tbl_id>", tbl_id 아님)
    chart: dict | None  # 그린 차트 데이터 (ChartSpec JSON, kosis_chat.chart.module.chart_data)
    outcome: Outcome | None
    degraded: bool  # 2차 리랭커가 실패해 실전 2가 1차 순서로 대신 답함 (plans/agent-graph-refactor.md P4)
    # 멀티쿼리 (T3-28, 이번 턴 상태)
    sub_questions: list[str]  # 하위 질문 (둘 이상일 때만, 아니면 [])
    combine_op: str | None  # 하위 답 두 개를 합칠 계산 diff | sum | ratio
    split_by: str | None  # 누가 나눴나 rule | llm
    sub_tables: list[str | None] | None  # T3-123: 하위 질문마다 직전 multi에서 이어받은 표(검색 건너뜀), 없으면 None(검색)
    sub_found: Annotated[list[SubFound] | None, add_or_reset]  # T3-126: 검색 워커 결과 (Send 분기마다 하나)
    sub_done: Annotated[list[SubDone] | None, add_or_reset]  # T3-126: 계산 워커 결과
    sub_results: list[dict] | None  # 하위 질문마다 {"question", "table_key", "outcome", "reason", "text", "answer"}
    combined: dict | None  # combine_values 툴 결과 {"op", "value", "unit", "inputs", "reason"}
    # ReAct 단계 판단 (T3-03, graph/react.py)
    pending_clarify: str | None  # 대화 상태: 이해 단계가 되물은 원 질문. 다음 턴 답과 합쳐 재작성한 뒤 비운다
    clarify_question: str | None  # T3-114: 되물을 원 질문이 이번 원문과 다를 때(지역 되묻기 답으로 고친 문장이 또 되묻기)
    topic_entry: str | None  # T3-114: 이번 턴을 주제 질문으로 남길 문장이 원문과 다를 때(지역 되묻기 답으로 고친 질문)
    region_clarify: dict | None  # T3-114 대화 상태: 지역 오타로 되물었으면 {"unclear", "guess", "question"}. 다음 턴 답에 쓰고 비운다
    intent: str  # 이해 단계 Action: template | clarify | rewrite | search
    template: str | None  # 템플릿 즉시 답변 종류 greeting | not_statistics
    missing: list[str]  # 되묻기에서 빠졌다고 본 슬롯 (지표·지역·기간)
    rewrite_source: str | None  # 재작성 입력 (원 질문, 되묻기 답)
    rewrite_feedback: str | None  # 직전 재작성의 실패 이유 (충분성 판단 · 검색 거절 Observation)
    rewrite_tries: int  # 이번 턴 재작성 횟수 (최대 2 = 1회 재시도)
    rewritten: bool  # 검색에 재작성 문장을 쓰는가
    researched: bool  # 검색 거절 후 재작성·재검색을 이미 했는가 (1회)
    review: dict | None  # 검수 결과 {"source", "chart", "numbers_verified"}
    answer_text: str | None  # 검수 뒤 답 문장 (출처 줄이 없으면 코드가 붙인 것)
    search_question: str | None  # candidates가 후보를 찾은 문장 = search_tables 툴 인자 (T3-60)
    # T3-72 검색용 문장 (graph/queries.py, T3-113: 계산용 문장은 없앴다). 다음 턴으로 넘기지 않는다(active_question은 resolved_question 그대로)
    queries_done: bool  # 이번 턴에 rewrite_queries 툴을 이미 불렀는가 (턴당 1회)
    search_query: str | None  # 검색용 문장(검사에 걸려도 씀, form만 버림). None이면 검색은 지금 문장(원문 · 이월 문장)을 쓴다
    key_fact_id: str | None  # 12/3 QA: 화면의 핵심 수치로 보일 fact id(pick_key_fact). None이면 프런트가 첫 숫자를 보인다
    search_parts: list[str] | None  # T3-73: 지표별 검색 문장(2~3개, T3-113: 검사에 걸려도 씀). None이면 한 번만 검색한다
    operand_keys: list[str] | None  # T3-100: 지표(피연산자)마다 고른 표 2~3개(composite일 때만). 실전 1 다중 표 경로에 함께 넘긴다
    route: str | None  # T3-102 표 계획: single | multi_table | decompose (계획을 거치지 않은 턴은 None = single)
    plan_keys: list[str] | None  # T3-102: multi_table일 때 표 계획이 1차 리랭커 상위 후보에서 고른 표 2~3개
    multi_answered: bool  # T3-101: 이번 턴이 표가 다른 하위 질문으로 답했나 (finalize가 active_multi로 옮김)
    refusal_reason: str | None  # 이번 턴 거절 이유 (gate 이유 또는 템플릿 종류). 직전 턴 검색 결과와 섞이지 않게 따로 둔다
    trace: list[dict]  # 단계별 {"step", "action", "by", "thought"} (턴마다 비움)


# 체크포인트에서 다시 읽어도 되는 타입 목록. AgentState에 넣는 Pydantic 모델을 여기에 적는다.
# LangGraph checkpoint 직렬화기는 목록에 없는 타입을 읽을 때 경고를 내고, 이후 버전에서는 막는다
# (LANGGRAPH_STRICT_MSGPACK). 안쪽 모델(TableCandidate, StatAnswer 등)은 바깥 모델이 다시 만들므로 적지 않아도 된다.
# AgentState에 새 모델 필드를 추가하면 이 목록에도 추가해야 한다(tests/test_agent_graph.py가 경고 여부로 확인).
CHECKPOINT_TYPES = (SearchOutput, StatOutput, ChartSpec)


def _serde() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=list(CHECKPOINT_TYPES))


def new_checkpointer() -> InMemorySaver:
    """대화를 thread_id별로 잇는 메모리 checkpointer. 위 CHECKPOINT_TYPES만 다시 읽도록 허용한다.
    평가(build_agent)와 테스트가 쓴다. 서비스는 postgres_checkpointer를 쓴다(T3-51)."""
    return InMemorySaver(serde=_serde())


def postgres_checkpointer(url: str):
    """서비스용 checkpointer (T3-51): 대화 상태를 PostgreSQL에 저장해 서버를 다시 켜거나 다른 노드로 가도 이어 묻는다.

    url은 SQLAlchemy 형식(`postgresql+psycopg://…`)도 받는다. 요청 처리기가 동기 함수라 동기 PostgresSaver와
    psycopg 연결 풀을 쓴다. checkpoint 테이블(checkpoints·checkpoint_blobs·checkpoint_writes·checkpoint_migrations)은
    LangGraph가 setup()으로 만들고 관리한다(Alembic 밖, migrations/env.py가 autogenerate에서 제외).
    직렬화 허용 목록은 메모리 checkpointer와 같다(CHECKPOINT_TYPES)."""
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    conninfo = url.replace("postgresql+psycopg://", "postgresql://", 1)
    pool = ConnectionPool(conninfo, max_size=10, open=True,
                          kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
    try:
        saver = PostgresSaver(pool, serde=_serde())
        saver.setup()
    except BaseException:  # 열지 못하면 재연결을 계속 시도하는 풀을 남기지 않는다
        pool.close()
        raise
    return saver


class ChatResult(BaseModel):
    """/chat/stream의 `result` 이벤트: 한 턴의 답, 표, 차트.

    앞쪽 필드(question, candidates, picked, no_answer, no_answer_reason, answer, answer_origin)는 프런트가
    실전 2의 옛 SearchResult에서 읽던 이름을 그대로 쓴다. 그래서 T3-00 UI가 바꾸지 않고 동작한다.
    outcome · attempted_keys · reused_table · degraded는 T3-23, resolved_question · interpreted_by · chart_type ·
    chart_note는 T3-27에서 추가한 선택 필드다(옛 프런트는 무시함).
    """

    question: str
    route: str  # "refuse" (실전 2 gate가 거절) | "found"
    candidates: list[TableCandidate] = Field(default_factory=list)
    picked: list[TableCandidate] = Field(default_factory=list)
    no_answer: bool  # outcome이 answered가 아니면 True
    no_answer_reason: str | None = None  # 검색 refusal_reason, 또는 실전 1 refusal.reason
    answer: str
    answer_origin: str  # "refusal" (코드 거절 문장: 실전 2 gate 또는 failed) | "stat" (실전 1 StatAnswer.text) | "chart" (차트만 다시 그린 턴의 코드 문장) | "multi" (멀티쿼리 하위 답을 이은 문장)
    table_key: str | None = None  # 답을 만든 tables.csv 키 ("<org_id>_<tbl_id>", tbl_id 아님)
    stat_answer: StatAnswer | None = None
    chart: dict[str, Any] | None = None  # 그린 차트 데이터 (ChartSpec JSON, 프런트가 Recharts로 그림. KOS-202), 없으면 None
    outcome: str | None = None  # answered | refused | clarify | failed
    attempted_keys: list[str] = Field(default_factory=list)  # 실전 1에 넘긴 표 키, 시도 순서대로 (대체 표 재시도 포함)
    reused_table: bool = False  # 지시어로 직전 표를 다시 씀 (검색 건너뜀)
    degraded: bool = False  # 2차 리랭커 실패 → 실전 2가 1차 순서로 대신 답함
    resolved_question: str | None = None  # 실전 1에 넘긴 문장 (이월이면 조건을 채운 독립 질문)
    interpreted_by: str | None = None  # rule | llm | none
    chart_type: str | None = None  # 사용자가 요청한 차트 종류
    chart_note: str | None = None  # 요청대로 못 그렸을 때의 안내
    sub_results: list[dict] | None = None  # 멀티쿼리 턴의 하위 답 (T3-28, graph AgentState.sub_results)
    combined: dict | None = None  # 하위 답 두 개를 코드가 합친 결과 (combine_values)
    intent: str | None = None  # T3-03 이해 단계 Action: template | clarify | rewrite | search
    trace: list[dict] = Field(default_factory=list)  # T3-03 단계별 Thought·Action
    review: dict | None = None  # T3-03 검수 결과
    search_question: str | None = None  # T3-72: 표 검색에 쓴 문장 (재작성했으면 검색용 문장)
    key_fact_id: str | None = None  # 12/3 QA: 핵심 수치로 보일 stat_answer fact id (8B 판단). None이면 첫 인용 숫자
    # 이 질문의 요청 ID = OTel trace ID = meta.trace_id (T3-51, docs/service/api.md 2). 피드백을 이 값으로 보낸다.
    # 그래프가 아니라 요청 처리기(backend/app/main.py)가 채운다. 그래프만 돌린 평가에서는 None.
    request_id: str | None = None


def chat_result(state: dict) -> ChatResult:
    """마지막 AgentState → ChatResult. 답 문장은 실전 1·2가 만든 것(또는 코드 고정 문장)을 그대로 옮긴다."""
    stat: StatOutput | None = state.get("stat")
    react = {"intent": state.get("intent"), "trace": state.get("trace") or [], "review": state.get("review")}
    # 검색 전에 끝난 턴(템플릿 즉시 답변 · 이해 단계 되묻기 · 재작성 2회 불충분): 직전 턴 검색 결과를 보이지 않는다.
    # 재작성이 충분하면 intent는 search로 바뀌므로, 끝에 rewrite가 남은 턴은 검색 전에 끝난 턴이다.
    if state.get("intent") in ("template", "clarify", "rewrite"):
        return ChatResult(question=state.get("question") or "", route="skip", no_answer=True,
                          no_answer_reason=state.get("refusal_reason"), answer=state["messages"][-1].content,
                          answer_origin="refusal", outcome=state.get("outcome"),
                          resolved_question=state.get("resolved_question"), **react)
    search: SearchOutput = state["search"]
    base = {"question": state.get("question") or search.question, "route": search.route,
            "candidates": search.candidates, "picked": search.picked, "outcome": state.get("outcome"), **react,
            "attempted_keys": [a["key"] for a in state.get("attempts") or []],
            "reused_table": bool(state.get("reused_table")), "degraded": bool(state.get("degraded")),
            "resolved_question": state.get("resolved_question"), "interpreted_by": state.get("interpreted_by"),
            "search_question": state.get("search_question"),
            "key_fact_id": state.get("key_fact_id"),
            "chart_type": state.get("chart_type"), "chart_note": state.get("chart_note"),
            "sub_results": state.get("sub_results"), "combined": state.get("combined")}
    if state.get("sub_results") is not None:  # 멀티쿼리 턴: 답 = 하위 답을 이은 문장, 표·답 = 마지막으로 답한 하위 질문
        answered = stat is not None
        return ChatResult(**base, no_answer=not answered, answer=state["messages"][-1].content, answer_origin="multi",
                          table_key=state.get("table_key"), stat_answer=stat.answer if stat else None)
    if state.get("chart_only"):  # 차트만 다시 그린 턴: 숫자는 직전 답 그대로, 답 문장은 코드 고정 문장
        return ChatResult(**base, no_answer=state.get("outcome") != "answered", answer=state["messages"][-1].content,
                          answer_origin="chart", table_key=state.get("active_table"), chart=state.get("chart"))
    if stat is None:  # 실전 1까지 가지 못함 → 마지막 AI 메시지(코드 거절 문장)가 답
        return ChatResult(**base, no_answer=True, no_answer_reason=search.refusal_reason,
                          answer=state["messages"][-1].content, answer_origin="refusal")
    answer = stat.answer
    return ChatResult(
        **base,
        no_answer=answer.outcome != "answered",
        no_answer_reason=answer.refusal.reason if answer.refusal else None,
        answer=state.get("answer_text") or answer.text,  # T3-03 검수 뒤 문장 (출처 줄이 없으면 코드가 붙임)
        answer_origin="stat",
        table_key=state.get("table_key"),
        stat_answer=answer,
        chart=state.get("chart"),
    )
