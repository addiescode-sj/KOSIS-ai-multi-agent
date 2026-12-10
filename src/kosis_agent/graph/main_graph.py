"""메인 그래프 (T3-03 옵션 B: 단계별 ReAct 판단). 단계 경계마다 Thought → Action을 한 번 정하고(graph/react.py),
조건부 경로는 그 Action 값만 읽는다. Observation은 실제 툴 결과다.

    START → understand ─(즉답 template: 인사·통계 무관)─────────────────────────────────→ finalize
                ├─(되묻기 clarify: 무엇을 찾는지 모름 → 다음 턴 답을 받아 rewrite)─────────→ finalize
                └─(검색 search) 아래 갈래 중 하나 (T3-102: 질의 이해는 표 개수를 정하지 않는다)
                   ├─(rewrite: 되묻기 답 · 다듬어야 검색 가능)→ rewrite ⟲(불충분 · 1회) ─(2회 불충분)→ finalize(clarify)
                   │                                              └─(충분)→ candidates
                   ├─(chart_only: "그 표로 막대그래프")→ chart ──────────────────────────────→ finalize
                   ├─(multi_again: 직전 multi의 지표들을 잇는 이어 묻기, T3-101)→ multi
                   ├─(reuse: 지시어·이월)→ statistics
                   └→ candidates ─(새 질문 턴)→ plan(1차 리랭커 상위 5개 표 + 질문, T3-102)
                         │                       ├─(decompose: 따로 답할 질문 둘 이상)→ multi ─(같은 표)→ chart → review → finalize
                         │                       │                                           └─(표가 다름)─────────→ finalize
                         │                       └─(single · multi_table: 표 2~3개를 함께)→ search
                         └─(이월·다시 찾기·재검색 턴)→ search
                      search ─(gate 거절 no_item · 재작성 전 · 판단 켜짐)→ rewrite → candidates (1회.
                               │    다시 쓴 문장이 원문과 같거나 불충분이면 → finalize(원래 거절), T3-103)
                               ├─(gate 거절 · 넘길 표 없음 = 답할 수 없음)→ finalize (툴 추가 호출 없음)
                               └─(답할 수 있음)→ statistics ─(답함)→ chart → review → finalize
                                                   ├─(표 불일치 · 예산 남음)→ statistics
                                                   ├─(이월 턴, 직전 표 표 불일치)→ candidates(다시 쓴 문장)
                                                   └─(되묻기 · 거절 · 예산 끝)→ finalize
    finalize → END   (outcome: answered | refused | clarify | failed)
    (rewrite ─(충분)→ candidates. understand가 판단을 시작할 때 원문으로 candidates 몫을 미리 돌린다: prefetch)

노드별 역할:
- understand 이번 턴 상태를 비우고 질의를 이해한다(classify_question 툴, T3-70). 매 턴 Qwen이 먼저 판단한다(Judge.understand).
             갈래는 즉답 · 되묻기 · 검색 셋이다(T3-102). 검색이면 직전 표 재사용(read_turn 이월·지시어)을 본다. 되묻기 다음
             턴이면 rewrite로 보낸다(pending_clarify). 표가 몇 개 필요한지(분해·다중 표)는 plan이 정한다.
             T3-60: read_turn 전에 후속 질문 규칙(graph/followup.py)을 본다. 지표만 바꾼 이월("이혼은?")과 직전 표에 없는
             시도("서울은?")는 다시 쓴 문장으로 새로 찾고, 시도를 더한 비교("부산이랑 비교해줘")는 직전 표에 묻는다.
             prefetch가 켜져 있으면 판단(Qwen)을 시작할 때 원문으로 candidates 몫을 옆 스레드에서 미리 돌린다.
- rewrite    rewrite_question 툴(T3-70): 검색에 쓸 한 문장으로 다시 쓴다(Judge.rewrite, 원문·이전 문장 낱말만 → grounded). 옵션 B면 Qwen이 충분성을
             판단해(Judge.sufficiency) 불충분하면 1회 더 쓴다. 판단 LLM이 없으면 되묻기 답을 원 질문 뒤에 붙인 문장을 쓴다.
- plan       plan_tables 툴(T3-102): 1차 리랭커 상위 5개 표 카드와 질문으로 single | multi_table | decompose를 정한다(27B).
             multi_table이면 후보 안에서 고른 표 2~3개를 statistics가 실전 1 다중 표로 먼저 묻는다. decompose의 하위 질문은
             분해기(split_question)가 만든다. 판단 LLM이 없으면 규칙 분해로 정한다.
- candidates 실전 2 검색의 후보 몫(parse → 목록들 → fuse → rerank1, LLM 없음, T3-60): retrieve_candidates 툴(T3-70).
             새 질문은 사용자 원문으로, 재작성·이월 턴만 다시 쓴 문장으로 찾는다. 같은 원문을 미리 찾아 뒀으면 그것을 쓴다.
- search     search_tables 툴: candidates가 찾아 둔 후보에 2차 리랭커 → gate(retrieval/search_steps.py). 2차 리랭커·gate
             결과(route·picked)가 "답할 수 있음/없음" 검수다(LLM 추가 호출 없음).
- statistics summarize_stat 툴(실전 1). 숫자와 답 문장은 실전 1이 만든다.
- multi      멀티쿼리 턴(T3-28, plan이 decompose일 때). 하위 질문마다 retrieve_candidates → search_tables(단일 턴과 같은 두
             단계, T3-70). 하위 질문의 2차 결과에 together가 있으면 그 표들로 먼저 묻는다(T3-102).
- chart      사용자가 차트를 요청했으면 make_chart 툴로 요청한 종류를 그리고, 아니면 실전 1이 준 ChartSpec을
             그대로 보낸다(dict 변환뿐이라 툴로 감싸지 않음. 차트는 summarize_stat 안 실전 1 chart 노드가 만든다. 요청하지 않은
             차트를 make_chart로 그리면 결과를 만드는 툴의 불필요한 호출 = extra_call). Vega-Lite는 없다(KOS-202).
- review     코드 검수: 출처 줄(chatTemplate = 실전 1 답 + `출처: KOSIS / 조사명 / 통계표명`)이 없으면 코드가 붙이고,
             실전 1 숫자 검증(numbers_verified)과 요청한 차트가 그려졌는지 기록한다(review_answer 툴, T3-70, LLM 없음).
- finalize   outcome과 답 메시지를 정한다. 답 문장은 실전 1·2 문장 또는 코드 고정 문장만 쓴다(LLM 문장 생성 없음).

노드는 실전 1·2를 직접 부르지 않고 LangChain 툴을 거친다(`execute_tool <name>` span = agent 계층 채점 근거).
판단 단계도 툴이다(T3-70, graph/step_tools.py): classify_question(understand) · rewrite_question(rewrite) ·
retrieve_candidates(candidates·미리 검색) · plan_tables(plan, T3-102) · review_answer(review). 채점은 이들과 search_tables를 "선택" 툴로 보고 감점하지
않는다. 결과를 만드는 툴(summarize_stat·make_chart·combine_values)을 골든에 없는데 부른 경우만 extra_call이다
(evals/evaluators/agent/tools.py, docs/pipeline-tracing-map.md 5장).
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from typing import Any, Literal

from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from kosis_agent.graph import coverage
from kosis_agent.graph.answer_checks import calc_refused, check_final, check_refused
from kosis_agent.graph.context import LLMReader, Mode, chart_request
from kosis_agent.graph.followup import RegionsOf, answer_place, fill_place, place_follow, sub_table, unclear_place
from kosis_agent.graph.multiquery import SplitReader
from kosis_agent.graph.react import TEMPLATES, Judge, Steps, clarify_text
from kosis_agent.graph.state import AgentState, SubDone, SubFound, remember_topic, topic_of
from kosis_agent.graph.step_tools import (compose_reasons, make_pick_key_fact_tool, make_rewrite_queries_tool,
                                          make_step_tools, picked_key, region_clarify_text)
from kosis_agent.retrieval.search import (MAX_TOGETHER, PREFETCH, make_retrieve_candidates_tool,
                                          make_search_tables_tool, operand_keys, together_keys)
from kosis_agent.retrieval.search_steps import SearchSteps
from kosis_agent.services.chart import CHART_NAMES, chart_payload, make_chart_tool
from kosis_agent.services.combine import combine_text, make_combine_values_tool
from kosis_agent.runtime import CALL_ORDER, call_order, call_prefix, stream_writer
from kosis_agent.services.statistics import make_summarize_stat_tool, reading_event
from kosis_chat.api import summarize_stat_run, summarize_stats_run
from kosis_chat.schemas.io import StatOutput
from kosis_chat.schemas.resources import LLMConfig as StatLLMConfig
from kosis_rag.parse.node import parse_query
from kosis_rag.parse.schemas import ParsedQuery
from kosis_rag.schemas.io import SearchOutput
from kosis_rag.shared.fields import table_regions
from kosis_rag.shared.tabletext import card_text

# summarize_stat의 조건 인자로 넘기는 ParsedQuery 필드 (= evals/schemas.ARG_FIELDS 중 summarize_stat에 해당하는 것)
CONDITION_FIELDS = ("period_start", "period_end", "regions", "dimensions")

# 실전 1이 이 이유로 거절하면 "질문은 괜찮은데 이 표가 맞지 않는다"는 뜻이라 다음 후보 표를 시도해 볼 만하다.
#   no_period(요청 기간이 표에 없음) · no_item(요청 항목이 표에 없음) · class_mismatch(분류가 그 수준·시점에 없음)
#   · out_of_scope(표 범위 밖. 표 키가 tables.csv에 없을 때도 이 이유: services/statistics.py)
# 나머지 이유(causal: 인과 질문, unit_mismatch, not_aggregatable, missing_value: 셀이 '-'·'X')는 질문이나 셀 자체의
# 문제라서, 표를 바꿔도 같은 답이 나오거나 다른 정의의 숫자를 섞게 된다. 그래서 다시 시도하지 않는다.
TABLE_MISMATCH = frozenset({"no_period", "no_item", "class_mismatch", "out_of_scope"})

# 실전 2 gate가 이 이유로 거절하면 재작성 후 1회 다시 검색한다. out_of_scope(주제가 색인 밖)는 다시 써도 범위 밖이라
# 재검색하지 않는다(틀린 표를 found로 고르는 위험만 생김, plans/T3-23.md Result).
RESEARCH_REASONS = frozenset({"no_item"})
RewriteMode = Literal["off", "search", "calc", "both"]  # T3-72: 어느 단계가 재작성 문장으로 원문을 대체하는가
MAX_REWRITES = 2  # 재작성 1회 + 재시도 1회 (Decision: 모든 재시도 최대 1회)

# 검색은 found인데 실전 1에 넘길 표가 하나도 없을 때의 답 (코드 고정 문장)
# T3-102: 표 계획이 보는 1차 리랭커 상위 후보 수
PLAN_TOP = 5

log = logging.getLogger(__name__)

NO_TABLE_TEXT = "질문에 맞는 통계표를 고르지 못했어요. 지표·지역·기간을 조금 더 구체적으로 물어봐 주세요."
# T3-119: 분해 턴에서 하위 질문 하나가 처리 중 오류로 끝났을 때 그 자리에 붙이는 문장 (다른 하위 질문 답은 그대로 낸다)
SUB_FAILED_TEXT = "이 부분은 처리 중 오류가 나서 답하지 못했어요. 이 질문만 따로 다시 물어봐 주세요."


def call_tool(tool: BaseTool, args: dict, config: RunnableConfig) -> ToolMessage:
    """노드에서 툴을 ToolCall 형태로 부른다.

    ToolCall(id 포함)로 불러야 content_and_artifact 툴이 ToolMessage(content, artifact)를 돌려준다. dict 인자만
    넘기면 artifact가 버려진다. 노드의 config를 넘겨야 이 턴의 콜백(OTel span) 아래에서 툴 span이 열린다.
    T3-118: 부른 순서 키(runtime.call_order)를 metadata에 넣어 span 속성으로 남긴다. 툴은 모두 여기서 부르므로 모든 툴 span에 키가 있다.
    """
    call = {"name": tool.name, "args": args, "id": f"call_{uuid.uuid4().hex[:12]}", "type": "tool_call"}
    config = {**config, "metadata": {**(config.get("metadata") or {}), CALL_ORDER: call_order()}}
    return tool.invoke(call, config)


def table_subs(stat: StatOutput | None, keys: list[str]) -> list[dict] | None:
    """T3-123: 표 여러 개를 함께 읽은 답(multi_table·composite, 시도 키 "A+B")을 다음 턴 이어 묻기가 고를 하위 질문 목록으로.

    하위 질문 문장이 없으므로 표마다 그 표에서 읽은 fact의 차원 값(항목 이름 등)을 이어 붙여 대신 쓴다. 이어 묻기는 이 문장의
    파서 지표로 표를 고른다(followup.sub_table). fact가 없는 표는 뺀다. 두 표 이상 남지 않으면 None(하위 질문 목록 아님).
    괄호는 지운다: "1인 (가구)"를 파서가 "1인가구"로 읽게."""
    if stat is None:
        return None
    labels: dict[str, list[str]] = {}
    for fact in stat.answer.result.facts:
        tbl = (fact.source_ref or "").split("|")[0]
        key = next((k for k in keys if k.split("_", 1)[-1] == tbl), None)
        if key is not None:
            labels.setdefault(key, []).extend(str(v) for v in (fact.dims or {}).values())
    subs = [{"question": re.sub(r"[()]", "", " ".join(labels[k])), "table_key": k} for k in keys if k in labels]
    return subs if len(subs) >= 2 else None


def candidate_keys(search: SearchOutput | None) -> list[str]:
    """실전 1에 넘길 수 있는 표 키, 시도할 순서대로: 실전 2가 고른 표(picked) 다음 나머지 후보(candidates), 중복 없이.

    키는 실전 2 결과 안에서만 고른다. 그래프가 표 키를 새로 만들지 않는다(표 ID 보존 원칙).
    """
    if search is None:
        return []
    return list(dict.fromkeys(c.key for c in [*search.picked, *search.candidates]))


def default_parser(search: Any) -> Callable[[str], ParsedQuery]:
    """실전 2 검색이 쓰는 것과 같은 질의 해석 규칙(parse_query + 시군구 사전).

    시군구 사전은 SearchModule.resources.sigungu에 이미 열려 있다(실전 2 parse 노드도 이것을 쓴다). 사전이 없는
    가짜 검색(테스트)에서는 시군구 없이 읽는다(시도 이름·연도·분류는 그대로 읽힘).
    """
    sigungu = getattr(getattr(search, "resources", None), "sigungu", None)
    return lambda question: parse_query(question, sigungu=sigungu)


def default_regions_of(search: Any) -> RegionsOf | None:
    """표 키 → 그 표가 가진 시도 이름(시도 칸이 없으면 None). 직전 표에 없는 시도를 묻는 이월 턴을 알아보는 데 쓴다
    (followup.region_gap). 표 목록이 없는 가짜 검색(테스트)이면 None(확인하지 않음 = 기존 동작)."""
    records = getattr(getattr(search, "resources", None), "records", None)
    return (lambda key: table_regions(records[key])) if records else None


def default_describe(search: Any) -> Callable[[str], str] | None:
    """표 키 → 표 계획(plan_tables)이 읽는 표 카드(실전 2 2차 리랭커가 읽는 것과 같은 card_text). 표 목록이 없는 가짜 검색이면 None."""
    records = getattr(getattr(search, "resources", None), "records", None)
    return (lambda key: card_text(records[key]) if key in records else key) if records else None


def step(state: AgentState, name: str, action: str, by: str, thought: str = "") -> list[dict]:
    """이번 턴 trace에 단계 하나를 더한 전체 목록(reducer 없이 노드가 전체 값을 돌려준다: 턴마다 understand가 비움)."""
    return [*(state.get("trace") or []), {"step": name, "action": action, "by": by, "thought": thought}]


def build_graph(search: Any, stat_llm: StatLLMConfig, *, retry_interval: float = 0.0,
                summarize: Callable[..., StatOutput] = summarize_stat_run,
                summarize_many: Callable[..., StatOutput] = summarize_stats_run, checkpointer: Any = None,
                alt_table_budget: int = 0, parse: Callable[[str], ParsedQuery] | None = None,
                interpreter: Mode = "hybrid", llm: LLMReader | None = None, splitter: SplitReader | None = None,
                judge: Judge | None = None, steps: Steps = "b", prefetch: bool = False,
                regions_of: RegionsOf | None = None, rewriter: Judge | None = None,
                rewrite_mode: RewriteMode = "off", stat_policy: Any = None, multi_search: bool = False,
                composite: bool = False, split: bool = True, key_judge: Judge | None = None,
                understand: str = "split", region_check: bool = False, calc_kinds: tuple[str, ...] = (),
                sub_workers: int = 4, check_retable: str = "off", reading_ops: bool = False):
    """메인 그래프를 compile한다.

    In: search = kosis_rag.api.SearchModule (테스트·stat_oracle에서는 .stream(SearchInput)만 있는 가짜);
        stat_llm = 실전 1의 LLMConfig (실전 2 LLMConfig와 다른 클래스·필드);
        retry_interval = 실전 1의 HCX 429 재시도 대기 초; summarize = 실전 1 summarize_stat_run (테스트에서는 가짜);
        summarize_many = 실전 1 summarize_stats_run (T3-61: 2차가 함께 읽으라고 한 표 2~3개, 테스트에서는 가짜);
        checkpointer = LangGraph checkpointer (None이면 턴 사이 상태를 잇지 않음, graph/state.new_checkpointer 권장);
        alt_table_budget = 첫 표가 표 불일치로 거절됐을 때 더 시도할 후보 표 수. 기본 0(끔, plans/T3-23.md Result).
        parse = 질문 → ParsedQuery (None이면 default_parser(search)). summarize_stat의 조건 인자를 채운다.
        interpreter·llm = 이월 해석(graph/context.py). splitter = 멀티쿼리 분해의 LLM 단계(graph/multiquery.py).
        judge = ReAct 단계 판단(graph/react.Judge, Qwen). None이면 판단 단계는 규칙만 쓴다.
        steps = off(판단 LLM 안 씀) | a(이해 + 검색 거절 후 재작성) | b(a + 재작성 충분성 판단 + 분해 검토, 기본).
        prefetch = understand 판단과 동시에 원문으로 검색 후보 몫을 미리 돌린다(T3-60, 서비스는 AGENT_PREFETCH 기본 켬).
        regions_of = 표 키 → 표의 시도(None이면 default_regions_of(search)). 직전 표에 없는 시도면 새로 찾는다.
        rewrite_mode = T3-72 검색용 문장(graph/queries.py): off(기본, 지금 동작) | search(검색 문장 대체) | both(= search,
            서버 설정 호환) | calc(= off, T3-113에서 계산용 문장을 없앴다 — 실전 1이 표 이름으로 다시 쓴다). off가 아니면 rewrite_queries 툴을 턴당 한 번 부르고, 지금의 재작성 LLM · 충분성 판단 ·
            거절 뒤 재검색은 돌지 않는다(되묻기 답 합치기는 규칙으로 남는다). 하위 질문으로 나눈 턴(multi)에는 쓰지 않는다.
        composite = T3-100 복합표 경로(기본 꺼짐). 켜면 (1) 규칙 분해 턴은 하위 질문마다 찾은 표가 서로 다른 2~3개일 때
            원문과 table_keys로 실전 1 다중 표 경로를 먼저 한 번 묻고, (2) 단일 턴은 지표별 검색(search_parts, multi_search와
            같은 후보 합치기)의 표를 지표마다 하나씩 골라 together로 넘기며, (3) review가 질문의 연도·표를 답이 다 덮었는지
            검사한다(graph/coverage.py). 켜면 지표별 검색 문장을 만들므로 rewriter가 필요하다.
        rewriter = 그 문장을 만드는 판단 모델(react.Judge, 서비스는 REWRITE_MODEL = 27B). None이면 원문을 쓴다.
        split = 질문을 하위 질문으로 나눌지(기본 True = 지금 동작). False는 l3 계산 평가용이다: 골든 질문 문장으로 정답 표를
            찾는 검색이 나뉜 조각을 알아보지 못한다(evals/runners/multiturn_dev.py).
        understand = T3-108 이어 묻기 판단: split(기본, 지금 동작: understand 판단 → read_turn 해석) | joint(이번 주제 질문들을
            보고 27B 한 번에 행동과 해석을 정함). joint는 judge가 있고 interpreter가 llm일 때만 켜진다(아니면 split).
            topic_questions(대화 상태)는 두 모드 모두 저장한다.
        region_check·calc_kinds = T3-109 답 직후 검사(graph/answer_checks.py, summarize_stat 툴 안). region_check =
            질문 시도와 답이 읽은 칸 지역 대조(AGENT_REGION_CHECK), calc_kinds = 거절할 계산 종류(AGENT_CALC_CHECK).
            기본 꺼짐(지금 동작).
        check_retable = T3-120 RETABLE(AGENT_CHECK_RETABLE): off(기본) | shadow | on. 실전 1이 "표에 묻는 칸이 없다"
            (check.final = refused:cell_lacking)로 거절한 첫 표 뒤, 검색 후보에 다음 표가 있으면 on은 그 표로 한 번 더
            묻고, shadow는 다시 묻지 않고 trace 사유에 would_retable만 남긴다. 다른 거절 사유는 그대로 끝난다.
        sub_workers = T3-118 질의 분해 턴(multi)에서 하위 질문을 동시에 돌리는 수(AGENT_SUB_WORKERS, 기본 4). 1이면 차례로
            (T3-118 이전 동작). 검색 단계와 계산 단계를 각각 동시에 돌리고, 그 사이(같은 표 되돌림·composite)는 모두 끝난 뒤 본다.
        reading_ops = T3-131 AGENT_READING_OPS(기본 꺼짐): 이어 묻기 해석 문장 검사(verify_reading)에서, 이번 질문에 계산
            단서(%·퍼센트·비율·합치면·대비·차지 등)가 있을 때만 계산 낱말(퍼센트·비율·비중·합계·합·대비·차지)을 직전·이번 질문에
            없어도 넘긴다. 검사에서 떨어진 이유는 스위치와 관계없이 trace(context reading_rejected)에 남는다.
    Out: AgentState 위의 compiled graph. stream_mode "custom"으로 돌리면 실전 2 노드마다 (노드 이름, trace 항목),
        그다음 실전 1 시도마다 ("stat", {"seconds", "key", "spans"})가 온다.
    Errors: 실전 1의 LLMKeyMissing·RuntimeError와 실전 2의 예외는 그대로 올라간다(SSE `error`). 판단 LLM의 장애는
        규칙 경로로 대신한다(react.safe).
    """
    if alt_table_budget < 0:
        raise ValueError("alt_table_budget cannot be negative")
    if check_retable not in ("off", "shadow", "on"):
        raise ValueError(f"check_retable must be off, shadow or on, not {check_retable!r}")
    if sub_workers < 1:
        raise ValueError("sub_workers must be at least 1")
    search_steps = SearchSteps(search)
    search_tables = make_search_tables_tool(search, search_steps)
    # stat_policy: 실전 1 PlanPolicy (T1-34, backend/app/config.stat_policy). None이면 실전 1 동작은 이전과 같다
    regions_of = regions_of or default_regions_of(search)
    summarize_stat = make_summarize_stat_tool(stat_llm, retry_interval=retry_interval, summarize=summarize,
                                              summarize_many=summarize_many, policy=stat_policy,
                                              region_check=region_check, calc_kinds=tuple(calc_kinds),
                                              sigungu=getattr(getattr(search, "resources", None), "sigungu", None),
                                              regions_of=regions_of)
    make_chart = make_chart_tool()
    combine_values = make_combine_values_tool()
    retrieve_candidates = make_retrieve_candidates_tool(search_steps)
    parse = parse or default_parser(search)
    judge = judge if steps != "off" else None
    if understand not in ("split", "joint"):
        raise ValueError(f"understand must be split or joint, not {understand!r}")
    # T3-108: joint는 판단 모델이 있고 이어 묻기를 27B가 읽는 모드(llm)일 때만. 아니면 split(지금 동작)으로 간다(재검토 2 4번)
    joint = understand == "joint" and judge is not None and interpreter == "llm"
    # T3-114: "작년 · 올해"를 셀 날짜 = 실전 1과 같은 STAT_TODAY(PlanPolicy.today). 없으면 그 말은 연도로 바꾸지 않는다
    today = getattr(stat_policy, "today", None)
    if rewrite_mode not in ("off", "search", "calc", "both"):
        raise ValueError(f"rewrite_mode must be off, search, calc or both, not {rewrite_mode!r}")
    # T3-113: 계산용 문장(calc_query)은 없다. both는 search와 같고 calc는 off와 같다(config가 경고를 남긴다)
    rewrite_mode = {"both": "search", "calc": "off"}.get(rewrite_mode, rewrite_mode)
    classify_question, rewrite_question, review_answer, plan_tables = make_step_tools(
        judge=judge, parse=parse, interpreter=interpreter, llm=llm, splitter=splitter, steps=steps, regions_of=regions_of,
        rewrite_llm=rewrite_mode == "off", describe=default_describe(search), split=split, joint=joint, today=today,
        reading_ops=reading_ops)
    pick_key_fact = make_pick_key_fact_tool(key_judge)  # 12/3 QA: key_judge(가벼운 8B)가 없으면 부르지 않는다
    # T3-73 multi_search: 지표가 둘 이상인 질문은 지표마다 후보를 따로 찾아 합친다(2차 리랭커는 원래 문장으로 고른다).
    # False(기본)면 툴 · 프롬프트 · 흐름이 이전과 같다. rewrite_mode가 off여도 켤 수 있다(그때 검색 문장은 원문).
    # T3-100 composite도 지표별 검색 문장과 후보 합치기를 쓴다(합친 후보 안에서 지표마다 표를 고름)
    parts_on = multi_search or composite
    rewrite_queries = (make_rewrite_queries_tool(rewriter, parse, parts=True, today=today) if parts_on
                       else make_rewrite_queries_tool(rewriter, parse, today=today))

    def queries(state: AgentState, config: RunnableConfig) -> dict:
        """T3-72: 이번 턴의 검색용 문장을 한 번 만든다(이미 만들었거나 꺼져 있으면 빈 dict).

        - 새 질문: 원문만 넘긴다. 되묻기 답을 합친 턴은 합친 문장을 넘긴다.
        - 이어 묻는 턴(이월 · 지시어 · 다시 찾는 이월): 원문 + 직전 질문을 넘긴다.
        T3-113: 검사(queries.broken)에 걸려도 문장을 쓰고 이유는 trace에만 남긴다(form만 버림 → 검색은 resolved_question).
        계산(실전 1)은 이 문장을 받지 않는다 — resolved_question을 받아 고른 표의 이름으로 다시 쓴다(T3-112).
        """
        if (rewrite_mode == "off" and not parts_on) or state.get("queries_done"):
            return {}
        question = state["question"]
        resolved = state.get("resolved_question") or question
        follows = bool(state.get("carried_over") or state.get("reused_table")
                       or (resolved != question and not state.get("rewritten")))
        source = resolved if state.get("rewritten") or state.get("placed") else question
        # T3-110: "거기"를 시도로 바꾼 문장은 혼자 선 질문이라 직전 질문을 넘기지 않는다(넘기면 "가장 많은 시도"로 되돌림, M2-3)
        previous = state.get("active_question") if follows and not state.get("placed") else None
        got = call_tool(rewrite_queries, {"question": source, "previous_question": previous}, config).artifact
        search_query = got["search_query"] if rewrite_mode == "search" else None
        flagged = got.get("search_flagged")
        note = (f"search 버림({flagged})" if flagged == "form" else f"search 검사 걸림({flagged}) · 사용") if flagged else ""
        thought = " · ".join([got["thought"], note]).strip(" ·")
        action = "rewritten" if search_query else "original"
        made = {"queries_done": True, "search_query": search_query,
                "trace": step(state, "queries", action, got["by"], thought)}
        if parts_on:  # 새 질문에만: 이어 묻는 턴은 직전 표를 쓰거나 이월 문장으로 찾는다
            search_parts = None if follows else got.get("search_parts")
            if why := got.get("parts_flagged"):  # form · count면 버렸고, 나머지는 쓰고 이유만 남긴다(T3-113)
                action = "parts_dropped" if why in ("form", "count") else "parts_flagged"
                made["trace"] = [*made["trace"], {"step": "queries", "action": action, "by": "rule", "thought": why}]
            made["search_parts"] = search_parts
        return made

    def understand_node(state: AgentState, config: RunnableConfig) -> dict:
        """Thought → Action: template | clarify | rewrite | search(·reuse·chart·multi). 이번 턴 상태를 비운다.
        분류는 classify_question 툴이 한다(T3-70). 노드는 툴 결과를 이번 턴 상태에 옮긴다."""
        question = state["messages"][-1].content
        fresh = {"question": question, "resolved_question": question, "interpreted_by": "none", "reused_table": False,
                 "carried_over": False, "placed": False, "fallback_searched": False, "relation": "new", "chart_requested": chart_request(question)[0],
                 "chart_type": chart_request(question)[1], "chart_only": False, "chart_note": None, "attempts": [],
                 "stat": None, "table_key": None, "chart": None, "outcome": None, "degraded": False,
                 "sub_questions": [], "combine_op": None, "split_by": None, "sub_tables": None, "sub_found": None, "sub_done": None, "sub_results": None,
                 "combined": None,
                 "intent": "search", "template": None, "missing": [], "rewrite_source": None, "rewrite_feedback": None,
                 "rewrite_tries": 0, "rewritten": False, "researched": False, "review": None, "answer_text": None,
                 "refusal_reason": None, "pending_clarify": None, "region_clarify": None, "clarify_question": None,
                 "topic_entry": None,
                 "search_question": None,
                 "queries_done": False,
                 "key_fact_id": None,
                 "search_query": None, "search_parts": None, "operand_keys": None, "route": None,
                 "plan_keys": None, "multi_answered": False,
                 "trace": []}
        pending = state.get("pending_clarify")
        if prefetch and not pending:  # 판단(Qwen)을 기다리는 동안 원문으로 검색 후보를 미리 찾는다. 안 쓰면 finalize에서 버린다
            ahead = {**config, "metadata": {**(config.get("metadata") or {}), PREFETCH: True}}
            search_steps.prefetch(question, config,
                                  lambda: call_tool(retrieve_candidates, {"question": question}, ahead).artifact)
        # T3-110 R3: "거기"가 직전 답의 시도를 가리키면 그 시도로 바꾼 문장을 판단에 넘긴다(state의 question은 원문 그대로)
        placed = fill_place(question, state.get("active_place"), parse) if state.get("active_question") else None
        new_measure = False
        if placed:  # 직전 연도를 잇고, 지표가 바뀌었는지 본다 (M2-3)
            placed, new_measure = place_follow(placed, state.get("active_question"), parse)
        args = {"question": placed or question, "previous_question": state.get("active_question"),
                "previous_table": state.get("active_table"), "pending_question": pending,
                "previous_multi": bool(state.get("active_multi", False))}
        if pending and (region := state.get("region_clarify")):  # T3-114: 지역 오타 되묻기의 답 턴
            args["pending_region"] = {"unclear": region.get("unclear"), "guess": region.get("guess")}
        if joint and (topic := topic_of(state)):  # T3-108: 이번 주제 질문들 + 직전 결과(이번 턴 상태를 비우기 전 값)
            args.update(history=topic, previous_outcome=state.get("outcome"))
        decided = call_tool(classify_question, args, config).artifact
        if placed:
            note = {"step": "context", "action": "place", "by": "rule", "thought": f"가리키는 곳 = 직전 답의 시도 → {placed}"}
            decided = {**decided, "trace": [note, *decided.get("trace", [])]}
            if decided.get("resolved_question") == placed:  # 바꾼 문장이 그대로 쓰였으면 원문과 달라진 이어 묻기다
                decided |= {"carried_over": True, "relation": "follow_up", "placed": True}
            if new_measure and decided.get("reused_table"):  # 지표가 바뀌었으면 직전 표가 아니라 새로 찾는다
                decided |= {"reused_table": False}
        elif state.get("active_question") and unclear_place(question, state.get("active_place"), parse):
            # T3-110: "거기"가 가리킬 시도가 하나로 정해지지 않으면 판단과 관계없이 되묻는다(직전 표 재사용·전국 답 금지)
            note = {"step": "context", "action": "clarify", "by": "rule", "thought": "가리키는 곳이 하나로 정해지지 않음 → 되묻기"}
            decided = {**decided, "intent": "clarify", "missing": ["지역"], "reused_table": False, "region_clarify": None,
                       "trace": [*decided.get("trace", []), note]}
        return {**fresh, **follow_subs(decided, state.get("active_subs"))}

    def follow_subs(decided: dict, subs: list[dict] | None) -> dict:
        """T3-123: 직전 multi 턴의 하위 질문을 잇는 이어 묻기면, 이은 하위 질문의 표를 검색 없이 쓴다.

        - 다시 나눈 턴(T3-101 multi_again): 하위 질문마다 sub_table → sub_tables. 못 고른 하위 질문은 지금처럼 검색한다.
        - 지표 하나만 이은 턴(search_again): 고른 표로 직전 표 재사용 턴처럼 답한다(reused_table). 그 표가 표 불일치로
          거절하면 이월 턴 규칙대로 다시 쓴 문장으로 검색한다(after_statistics의 carried_over 경로).
        """
        if not subs or decided.get("intent") != "search" or decided.get("chart_only") or decided.get("reused_table"):
            return decided
        if questions := decided.get("sub_questions"):
            tables = [sub_table(q, subs, parse, regions_of) for q in questions]
            if not any(tables):
                return decided
            note = {"step": "context", "action": "reuse_subs", "by": "rule",
                    "thought": f"직전 하위 질문의 표를 이어 씀: {tables}"}
            return {**decided, "sub_tables": tables, "trace": [*decided.get("trace", []), note]}
        if not decided.get("carried_over"):
            return decided
        if (key := sub_table(decided["resolved_question"], subs, parse, regions_of)) is None:
            return decided
        note = {"step": "context", "action": "reuse_sub", "by": "rule", "thought": f"직전 하위 질문의 표를 이어 씀: {key}"}
        return {**decided, "reused_table": True, "active_table": key, "trace": [*decided.get("trace", []), note]}

    def after_understand(state: AgentState) -> str:
        if state["intent"] in ("template", "clarify"):
            return "finalize"
        if state["intent"] == "rewrite":
            return "rewrite"
        if state["chart_only"]:
            return "chart"
        if state.get("sub_questions"):  # T3-101: 직전 multi의 지표들을 잇는 이어 묻기(classify가 다시 나눔). 새 질문 분해는 plan
            return send_searches(state)
        return "statistics" if state["reused_table"] else "candidates"

    def rewrite_node(state: AgentState, config: RunnableConfig) -> dict:
        """Action Input = 검색에 쓸 한 문장(rewrite_question 툴, T3-70). 원문·이전 문장 낱말만(grounded).
        옵션 B면 툴이 충분성도 판단한다."""
        args = {"source": state["rewrite_source"], "feedback": state.get("rewrite_feedback")}
        if state.get("researched"):  # T3-103: 검색 거절 뒤 재작성이 원문 그대로면 같은 검색을 다시 돌지 않는다
            args["original"] = state["question"]
        got = call_tool(rewrite_question, args, config).artifact
        trace = step(state, "rewrite", "rewrite", got["by"], got["thought"])
        update = {"resolved_question": got["question"], "rewritten": True, "rewrite_tries": state.get("rewrite_tries", 0) + 1}
        trace.append({"step": "sufficiency", "action": got["sufficiency"], "by": got["sufficiency_by"],
                      "thought": got["sufficiency_thought"]})
        if got["sufficiency"] == "sufficient":
            return {**update, "intent": "search", "trace": trace}
        if got["sufficiency"] == "same":  # after_rewrite가 finalize로 보내고, finalize는 원래 검색의 거절로 끝낸다
            return {**update, "intent": "rewrite", "trace": trace}
        return {**update, "intent": "rewrite", "missing": got["missing"],
                "rewrite_feedback": f"불충분: {got['sufficiency_thought']}", "trace": trace}

    def after_rewrite(state: AgentState) -> str:
        if state["intent"] == "search":
            return "candidates"
        if state.get("researched"):  # T3-103: 검색 거절 뒤 재작성은 한 번뿐. 원문 그대로·불충분이면 거절로 끝낸다
            return "finalize"
        return "rewrite" if state["rewrite_tries"] < MAX_REWRITES else "finalize"

    def candidates_node(state: AgentState, config: RunnableConfig) -> dict:
        """검색 후보 몫(T3-60): retrieve_candidates 툴이 rerank1까지 돌려 보관한다(LLM 없음, T3-70부터 툴). 고르기·거절은
        search 노드의 search_tables 툴이 한다.

        - 새 질문: 사용자 원문으로 찾는다(LLM의 영향을 재작성·이월 턴으로 좁힘). 미리 찾아 둔 원문 결과가 있으면 쓴다.
        - 재작성 턴: rewrite가 만든 문장(grounded)으로 찾는다.
        - 이월 턴인데 직전 표가 표 불일치로 거절함(after_statistics → 여기), 또는 understand가 직전 표를 쓰지 않기로 한
          이월 턴(지표만 바꾼 이월·직전 표에 없는 시도): 다시 쓴 독립 질문으로 찾는다.
        """
        made = queries(state, config)  # T3-72: 검색용 문장이 있으면 그것으로 찾는다(2차 리랭커도 같은 문장을 본다)
        state = {**state, **made}
        fallback = bool(state.get("carried_over") and (state["attempts"] or not state.get("reused_table")))
        question = state["resolved_question"] if (fallback or state.get("rewritten")) else state["question"]
        question = state.get("search_query") or question
        if not search_steps.use_prefetched(question, config):  # 미리 찾은 같은 질문이 있으면 툴을 다시 부르지 않는다
            call_tool(retrieve_candidates, {"question": question}, config)
        update: dict = {**made, "search_question": question}
        if parts_on and (search_parts := state.get("search_parts")):
            # T3-73: 지표마다 후보를 더 찾아 이번 검색 문장 후보와 합친다. search_tables는 합친 후보를 이번 검색 문장(재작성이 있으면
            # 재작성 문장, 12/7 사용자 결정)으로 고른다
            for part in search_parts:
                if part != question:
                    call_tool(retrieve_candidates, {"question": part}, config)
            added = search_steps.merge(question, search_parts, config)
            update["trace"] = step({**state, **update}, "candidates", "merged", "rule",
                                   f"지표별 검색 {len(search_parts)}개, 새로 들어온 표 {added}개")
        if fallback:  # 이제부터 직전 표가 아니라 새 검색 후보에서 고른다
            update.update(reused_table=False, fallback_searched=True)
        return update

    def after_candidates(state: AgentState) -> str:
        """T3-102: 새 질문 검색 턴은 표 계획을 한 번 거친다. 이월·다시 찾기 턴과 거절 뒤 재검색은 계획 없이 single이다."""
        if state.get("route") is None and not state.get("carried_over"):
            return "plan"
        return "search"

    def plan_node(state: AgentState, config: RunnableConfig) -> dict:
        """표 계획(plan_tables 툴, T3-102): 1차 리랭커 상위 PLAN_TOP개 표 + 질문 → single | multi_table | decompose.
        판단과 분해는 검색 문장이 아니라 사용자 문장(재작성 턴이면 다시 쓴 문장)으로 한다(검색용 낱말 나열은 나누지 않음)."""
        question = state["resolved_question"] if state.get("rewritten") else state["question"]
        tables = search_steps.peek(state["search_question"], config, PLAN_TOP)
        got = call_tool(plan_tables, {"question": question, "tables": tables}, config).artifact
        thought = got["thought"] + (f" · 표 {got['plan_keys']}" if got["plan_keys"] else "") + \
            (f" · 하위 질문 {len(got['sub_questions'])}개" if got["sub_questions"] else "")
        return {"route": got["route"], "plan_keys": got["plan_keys"], "sub_questions": got["sub_questions"],
                "combine_op": got["combine_op"], "split_by": got["split_by"],
                "trace": step(state, "plan", got["route"], got["by"], thought)}

    def after_plan(state: AgentState) -> str:
        return send_searches(state) if state["route"] == "decompose" else "search"

    def search_node(state: AgentState, config: RunnableConfig) -> dict:
        """표를 고른다: search_tables 툴(2차 리랭커 → gate). 2차 리랭커·gate 결과가 "답할 수 있음/없음" 검수다.
        2차 리랭커가 실패했으면 degraded. 질문은 candidates가 찾은 문장 그대로다(툴 인자 = 그 문장)."""
        question = state["search_question"]
        out: SearchOutput = call_tool(search_tables, {"question": question}, config).artifact
        degraded = any(s.get("node") == "rerank2" and s.get("stage2_error") for s in out.spans)
        answerable = out.route == "found" and bool(candidate_keys(out))
        thought = (f"넘길 표 {candidate_keys(out)[:3]}" if answerable
                   else f"gate 거절: {out.refusal_reason or '넘길 표 없음'}")
        # T3-100: 지표별 검색이 돈 턴이면 2차 리랭커 결과 안에서 지표마다 표를 하나씩 고른다(2차 리랭커를 더 부르지 않음)
        parts = search_steps.part_keys(question, config)
        operands = operand_keys(out, parts) if composite else []
        if operands:
            thought += f" · 지표별 표 {operands}"
        return {"search": out, "degraded": degraded, "refusal_reason": out.refusal_reason, "operand_keys": operands or None,
                "researched": bool(state.get("researched") or state.get("rewritten")),
                "trace": step(state, "verify", "answerable" if answerable else "unanswerable", "rerank2", thought)}

    def after_search(state: AgentState) -> str:
        out = state["search"]
        if out.route == "found" and next_table(state) is not None:
            return "statistics"
        if (out.route == "refuse" and out.refusal_reason in RESEARCH_REASONS and judge is not None
                and rewrite_mode == "off" and not state.get("researched") and not state.get("carried_over")):
            return "rewrite_after_search"  # Observation(거절 이유)을 보고 1회만 다시 쓴다
        return "finalize"  # 답할 수 없음: 툴을 더 부르지 않고 끝낸다

    def research_node(state: AgentState) -> dict:
        """검색 거절 Observation을 재작성 입력으로 넘긴다(재작성 → 재검색 1회).
        후보 표 이름은 넣지 않는다(T3-103: 재작성은 원문 낱말만 쓸 수 있고, 표 이름을 주면 형제 표로 끌린다, KOS-192)."""
        out = state["search"]
        return {"rewrite_source": f"질문: {state['question']}", "rewrite_tries": 0, "researched": True,
                "rewrite_feedback": f"검색 결과 맞는 표 없음({out.refusal_reason})"}

    def next_table(state: AgentState) -> str | None:
        """다음에 실전 1에 넘길 표 키. 지시어 턴은 직전 표 하나만 쓴다(사용자가 가리킨 표를 몰래 바꾸지 않음)."""
        tried = {a["key"] for a in state["attempts"]}
        if state["reused_table"]:
            return None if tried else state["active_table"]
        return next((k for k in candidate_keys(state["search"]) if k not in tried), None)

    def ask(question: str, key: str, config: RunnableConfig, keys: list[str] | None = None, *,
            retry: bool = False, asked: str | None = None) -> StatOutput:
        """summarize_stat 툴 한 번: 질문 + 표 키 + 그 질문을 실전 2 규칙으로 읽은 조건 4개.
        keys(T3-61)가 있으면 표 여러 개를 함께 넘긴다(첫 표 = key). 없으면 인자는 예전과 같다.
        부르기 직전에 `reading` 이벤트(읽을 표 이름 + 읽은 조건, T3-105)를 낸다. 실전 1을 부르는 곳은 여기 한 곳이라
        단일·다중 표·분해·직전 표 재사용·재시도 턴이 모두 이 이벤트를 낸다. retry = 이 턴에서 다른 표로 다시 묻는 중.
        asked = 사용자 쪽 문장(해석된 질문). 툴이 입력 초과 재시도에 쓴다(T3-110). T3-113 뒤로는 question과 같다."""
        parsed = parse(question)
        if writer := stream_writer():
            writer(("reading", reading_event(keys or [key], parsed, retry=retry)))
        args = {"question": question, "table_key": key,
                **{field: getattr(parsed, field) for field in CONDITION_FIELDS}}
        if keys:
            args["table_keys"] = keys
        if asked and asked != question:
            args["asked_question"] = asked
        return call_tool(summarize_stat, args, config).artifact

    # T3-126: 질의 분해 턴 = Send 두 번. sub_search(하위 질문마다) → multi_join(같은 표·composite 판단) → sub_answer(하위
    # 질문마다) → multi_merge(하위 질문 순서로 합침·combine_values). T3-118의 스레드 fan_out을 그래프 분기로 옮겼고 동작은 같다.
    # 워커는 리듀서 키(sub_found·sub_done)에만 쓴다(같은 슈퍼스텝에서 LastValue 키를 둘이 쓰면 InvalidUpdateError).
    # SearchOutput·StatOutput·예외는 checkpoint에 싣지 않고(P7, 예외는 직렬화 불가) 턴 안 보관함(held)으로 넘긴다.
    # ponytail: held는 프로세스 메모리라 워커와 join 사이에 프로세스가 죽은 턴은 checkpoint에서 이어 돌 수 없다(턴 오류로 끝남)
    held: dict[str, dict] = {}

    def sub_keys(state: AgentState) -> list[str | None]:
        """하위 질문마다 실전 1에 넘길 첫 표: 이어받은 표(T3-123) 아니면 검색 워커가 고른 표."""
        found = {f["index"]: f for f in state.get("sub_found") or []}
        reused = state.get("sub_tables") or [None] * len(state["sub_questions"])
        return [k or found.get(i, {}).get("key") for i, k in enumerate(reused)]

    def send_searches(state: AgentState) -> list[Send] | str:
        """하위 질문마다 검색 워커 하나. 이어받은 표가 있는 하위 질문은 검색하지 않는다(T3-123). 모두 이어받았으면 바로 join."""
        reused = state.get("sub_tables") or [None] * len(state["sub_questions"])
        batch = call_order()  # 이 묶음의 순서 키: 워커 i의 호출 = [묶음, i, n]
        return [Send("sub_search", {"index": i, "question": q, "order": [*batch, i], "ref": f"{batch[-1]}.{i}"})
                for i, (q, k) in enumerate(zip(state["sub_questions"], reused)) if not k] or "multi_join"

    def sub_search(task: dict, config: RunnableConfig) -> dict:
        """하위 질문 하나의 검색: 단일 턴과 같은 두 단계(T3-70) 후보 → 고르기. 예외는 그 하위 질문만 실패로 남긴다(T3-119)."""
        out, error = None, None
        with call_prefix(task["order"]):
            try:
                call_tool(retrieve_candidates, {"question": task["question"]}, config)
                out = call_tool(search_tables, {"question": task["question"]}, config).artifact
            except Exception as e:  # noqa: BLE001 - 모든 하위 질문이 실패했을 때만 join에서 다시 던진다
                error = e
        held[task["ref"]] = {"search": out, "error": error}
        found: SubFound = {"index": task["index"], "ref": task["ref"], "failed": error is not None}
        if out is not None:
            found.update(route=out.route, refusal_reason=out.refusal_reason, refusal_text=out.refusal_text,
                         key=(candidate_keys(out) or [None])[0] if out.route == "found" else None,
                         together=together_keys(out),
                         degraded=any(s.get("node") == "rerank2" and s.get("stage2_error") for s in out.spans))
        return {"sub_found": [found]}

    def multi_join(state: AgentState, config: RunnableConfig) -> dict:
        """검색이 모두 끝난 뒤 한 번: 같은 표 되돌림·composite 판단 (T3-28·T3-100, 지금까지의 multi 노드 앞부분).

        - 같은 표 되돌림: 하위 질문이 모두 같은 표를 찾으면 나누지 않은 것으로 보고 원문 한 번으로 묻는다.
        - 하위 질문이 모두 예외면 예전처럼 턴 오류(원래 예외를 그대로 던짐, backend가 종류로 분류)."""
        subs = state["sub_questions"]
        found = sorted(state.get("sub_found") or [], key=lambda f: f["index"])
        got = {f["index"]: held.pop(f["ref"]) for f in found}
        errors = [got.get(i, {}).get("error") for i in range(len(subs))]
        if all(errors):
            raise errors[0]  # 모두 실패: 예전처럼 턴 오류(SSE error)
        for f in found:  # 검색에서 실패한 하위 질문의 예외는 merge가 "모두 실패" 판단에 쓴다
            if f["failed"]:
                held[f["ref"]] = {"error": got[f["index"]]["error"]}
        keys = sub_keys(state)
        searched = [got[f["index"]]["search"] for f in found if got[f["index"]]["search"] is not None]
        # 검색을 하나도 하지 않은 턴은 search(대화 상태)를 직전 턴 것으로 둔다(직전 표 재사용 턴과 같음)
        base = {**({"search": searched[-1]} if searched else {}), "degraded": any(f.get("degraded") for f in found),
                "trace": step(state, "verify", "answerable" if any(keys) else "unanswerable", "rerank2",
                              f"하위 질문 {len(subs)}개의 표: {keys}")}
        if keys[0] is not None and len(set(keys)) == 1:  # 같은 표: 원문 한 번
            # 이어 묻기 원문("2020년은?")에는 연도·지표가 빠져 있으므로 understand가 정한 문장으로 묻는다 (T3-101).
            # T3-113: 계산용 재작성 문장은 없다. 실전 1이 고른 표의 이름으로 다시 쓴다(T3-112)
            stat = ask(state.get("resolved_question") or state["question"], keys[0], config,
                       asked=state.get("resolved_question") or state["question"])
            answer = stat.answer
            return {**base, "sub_questions": [], "stat": stat, "table_key": keys[0],
                    "attempts": [{"key": keys[0], "outcome": answer.outcome,
                                  "reason": answer.refusal.reason if answer.refusal else None}]}
        attempts: list[dict] = []
        if composite and None not in keys and 2 <= len(set(keys)) == len(keys) <= MAX_TOGETHER:
            # T3-100: 하위 질문마다 찾은 표가 모두 다르면, 원문(공통 조건·계산 의도가 다 있음)과 그 표들을 실전 1 다중 표 경로에
            # 한 번에 넘긴다. 파생값(차이·비율·연도별 계산)은 실전 1 코드가 계산한다. 답하면 이 답으로 끝낸다(뒤에 다른
            # summarize_stat 호출이 없어 이 턴의 마지막 호출 = 이 답). 답하지 못하면 하위 질문별 답으로 내려간다.
            whole = state.get("resolved_question") or state["question"]
            try:
                stat, error = ask(whole, keys[0], config, keys=keys, asked=whole), None
            except Exception as e:  # noqa: BLE001 - T3-119: 다중 표 한 번이 오류면 하위 질문별 답으로 내려간다
                stat, error = None, e
            if error is not None:
                log.warning("composite ask failed, answering sub-questions one by one", exc_info=error)
                attempts.append({"key": "+".join(keys), "outcome": "failed", "reason": "error"})
            else:
                answer = stat.answer
                attempts.append({"key": "+".join(keys), "outcome": answer.outcome,
                                 "reason": answer.refusal.reason if answer.refusal else None})
                if answer.outcome == "answered":
                    return {**base, "sub_questions": [], "stat": stat, "table_key": keys[0], "operand_keys": keys,
                            "attempts": attempts}
        return {**base, "attempts": attempts}

    def send_answers(state: AgentState) -> list[Send] | str:
        """join이 원문 한 번으로 끝낸 턴(sub_questions = [])은 차트·끝으로, 아니면 검색에서 실패하지 않은 하위 질문마다 계산 워커."""
        if not state["sub_questions"]:  # 같은 표 되돌림·composite 답함 = 한 턴 질문과 같은 경로
            return "chart" if state["attempts"][-1]["outcome"] == "answered" else "finalize"
        found = {f["index"]: f for f in state.get("sub_found") or []}
        batch = call_order()
        # 검색에서 이미 실패한 하위 질문은 툴을 부르지 않으므로 워커가 없다(merge가 오류 안내를 붙임). join이 "모두 실패"를
        # 이미 걸렀으므로 목록은 비지 않는다.
        return [Send("sub_answer", {"index": i, "question": q, "key": k, "found": found.get(i, {}),
                                    "order": [*batch, i], "ref": f"{batch[-1]}.{i}"})
                for i, (q, k) in enumerate(zip(state["sub_questions"], sub_keys(state)))
                if not found.get(i, {}).get("failed")]

    def answer_sub(question: str, found: dict, key: str | None, config: RunnableConfig
                   ) -> tuple[dict, list[dict], StatOutput | None]:
        """하위 질문 하나의 답: (sub_results 항목, 이 하위 질문의 attempts, 답했으면 StatOutput). found = 검색 투영(이어받은 표면 {})."""
        if key is None:
            text = (found.get("refusal_text") or NO_TABLE_TEXT) if found.get("route") == "refuse" else NO_TABLE_TEXT
            return ({"question": question, "table_key": None, "outcome": "refused", "reason": found.get("refusal_reason"),
                     "text": text, "answer": None}, [], None)
        tried: list[dict] = []
        stat = None
        if together := found.get("together"):  # T3-102: 하위 질문 하나도 2차 리랭커가 함께 읽을 표를 냈으면 먼저 그 표들로
            stat = ask(question, together[0], config, keys=together)
            answer = stat.answer
            tried.append({"key": "+".join(together), "outcome": answer.outcome,
                          "reason": answer.refusal.reason if answer.refusal else None})
            # 답하지 못하면 표 하나로 다시(T3-61과 같은 규칙). T3-109 S2 계산 거절은 표를 줄여도 같아 다시 묻지 않는다
            # T3-120 R1: 실전 1 검사 실패 거절도 표 하나로 다시 묻지 않는다
            if answer.outcome != "answered" and not calc_refused(answer) and not check_refused(stat):
                stat = None
        if stat is None:
            stat = ask(question, key, config, retry=bool(together))
            answer = stat.answer
            tried.append({"key": key, "outcome": answer.outcome,
                          "reason": answer.refusal.reason if answer.refusal else None})
        reason = answer.refusal.reason if answer.refusal else None
        text = answer.text
        if answer.outcome == "answered":  # T3-103: 하위 답도 출처 줄·숫자 검증을 코드가 검수한다(단일 턴 review와 같음)
            args = {"text": text, "source": answer.source.model_dump(mode="json") if answer.source else None,
                    "numbers_verified": answer.numbers_verified, "numbers_origin": answer.numbers_origin,
                    "chart_drawn": False, "chart_available": False}
            text = call_tool(review_answer, args, config).artifact["text"]
        result = {"question": question, "table_key": key, "outcome": answer.outcome, "reason": reason,
                  "text": text, "answer": answer.model_dump(mode="json")}
        return result, tried, stat if answer.outcome == "answered" else None

    def failed(question: str, key: str | None, error: Exception) -> tuple[dict, list[dict], None]:
        """T3-119: 예외로 끝난 하위 질문. 그 자리에 오류 안내를 붙이고 다른 하위 질문 답은 그대로 낸다(지어내지 않음)."""
        log.warning("sub-question failed: %r (table %s)", question, key, exc_info=error)
        tried = [{"key": key, "outcome": "failed", "reason": "error"}] if key else []
        return ({"question": question, "table_key": key, "outcome": "failed", "reason": "error",
                 "text": SUB_FAILED_TEXT, "answer": None}, tried, None)

    def sub_answer(task: dict, config: RunnableConfig) -> dict:
        """하위 질문 하나의 계산(실전 1)·검수. 예외는 그 하위 질문만 오류 안내로 남긴다(T3-119)."""
        error = None
        with call_prefix(task["order"]):
            try:
                result, tried, stat = answer_sub(task["question"], task["found"], task["key"], config)
            except Exception as e:  # noqa: BLE001 - 모든 하위 질문이 실패했을 때만 merge에서 다시 던진다
                (result, tried, stat), error = failed(task["question"], task["key"], e), e
        held[task["ref"]] = {"stat": stat, "error": error}
        done: SubDone = {"index": task["index"], "ref": task["ref"], "result": result, "tried": tried}
        return {"sub_done": [done]}

    def multi_merge(state: AgentState, config: RunnableConfig) -> dict:
        """하위 답을 하위 질문 순서로 합친다(T3-118 전과 같은 순서). 표가 다른 두 하위 답이면 combine_values (T3-28).

        하위 질문 하나가 검색·실전 1 거절이면 거절 문장을, 예외면 오류 안내를 그 자리에 붙인다. 모두 예외일 때만 턴 오류."""
        subs = state["sub_questions"]
        done = {d["index"]: d for d in state.get("sub_done") or []}
        found = {f["index"]: f for f in state.get("sub_found") or []}
        rows = []  # (sub_results 항목, attempts, StatOutput | None, 예외 | None)
        for i, question in enumerate(subs):
            if i in done:
                kept = held.pop(done[i]["ref"])
                rows.append((done[i]["result"], done[i]["tried"], kept["stat"], kept["error"]))
            else:  # 검색에서 실패한 하위 질문
                error = held.pop(found[i]["ref"])["error"]
                rows.append((*failed(question, None, error), error))
        if all(error for *_, error in rows):
            raise next(error for *_, error in rows)  # 모두 실패: 예전처럼 턴 오류
        results = [result for result, *_ in rows]
        attempts = [*state["attempts"], *(a for _, tried, *_ in rows for a in tried)]
        last = next(((stat, result["table_key"]) for result, _, stat, _ in reversed(rows) if stat is not None), None)
        combined = None
        if state.get("combine_op") and len(results) == 2 and all(r["outcome"] == "answered" for r in results):
            args = {"op": state["combine_op"], "answers": [r["answer"] for r in results]}
            combined = call_tool(combine_values, args, config).artifact
        update = {"sub_results": results, "combined": combined, "attempts": attempts}
        if last is not None:  # 다음 턴의 "그 표"는 마지막으로 답한 하위 질문의 표 (plans/T3-28.md 한계)
            # T3-101: 다음 턴의 직전 질문은 마지막 하위 질문이 아니라 이번 턴 질문 전체(resolved_question을 덮지 않음).
            # 마지막 하위 질문만 넘기면 앞 지표가 대화에서 사라진다(plans/T3-101.md 원인 1)
            update.update(stat=last[0], table_key=last[1], multi_answered=True)
        # ponytail: 멀티쿼리 답에는 차트를 그리지 않는다(merge 뒤는 늘 finalize). 하위 답마다 차트가 필요해지면 추가
        return update

    def statistics_node(state: AgentState, config: RunnableConfig) -> dict:
        """표 하나로 실전 1에 답을 받는다. 숫자와 답 문장은 실전 1의 코드가 만든다.

        질문은 해석된 문장(resolved_question): 이월 턴이면 조건을 채운 독립 질문, 재작성 턴이면 다시 쓴 문장.
        """
        # T3-113: 검색을 건너뛴 턴(직전 표 재사용)에서 계산용 문장만을 위해 rewrite_queries를 부르던 것을 없앴다
        key = next_table(state)
        question = state.get("resolved_question") or state["question"]
        asked = state.get("resolved_question") or state["question"]  # T3-110: 사용자 쪽 문장 (입력 초과 재시도)
        attempts = list(state["attempts"])
        # T3-61: 새 검색의 첫 시도이고 2차가 "함께 읽어야 할 표"를 냈으면 그 표들을 한 번에 묻는다.
        # 멀티 답이 답함이 아니면 지금 경로(첫 표 하나)로 다시 묻는다: 한 표 경로보다 나빠지지 않게.
        # 시도 기록의 key는 "A+B"라서 next_table이 첫 표를 건너뛰지 않는다.
        first = not state["reused_table"] and not attempts
        # T3-102: 표 계획이 multi_table로 고른 표가 먼저, 없으면 2차 리랭커의 together(T3-61)
        together = (state.get("plan_keys") or together_keys(state.get("search"))) if first else []
        # T3-100: 2차 리랭커가 함께 읽을 표를 내지 않았으면 지표별 검색으로 고른 표(composite일 때만 상태에 있음)를 쓴다
        if not together and first:
            together = state.get("operand_keys") or []
        if together:
            stat = ask(question, together[0], config, keys=together, asked=asked)
            answer = stat.answer
            reason = answer.refusal.reason if answer.refusal else None
            attempts.append({"key": "+".join(together), "outcome": answer.outcome, "reason": reason})
            # T3-109 S2 계산 거절은 표를 줄여 다시 물어도 같은 계산이라 그대로 끝낸다
            # T3-120 R1: 실전 1이 검사 실패를 종류별로 거절했으면(STAT_CHECK_FAIL=on) 그것도 그대로 끝낸다
            if answer.outcome == "answered" or calc_refused(answer) or check_refused(stat):
                return {"attempts": attempts, "stat": stat, "table_key": together[0],
                        "trace": step(state, "answer", answer.outcome, "phase1", "together " + "+".join(together))}
        stat = ask(question, key, config, retry=bool(attempts), asked=asked)
        answer = stat.answer
        reason = answer.refusal.reason if answer.refusal else None
        attempts = [*attempts, {"key": key, "outcome": answer.outcome, "reason": reason}]
        why = reason or ""
        if check_retable == "shadow" and retable(stat, {**state, "attempts": attempts}):
            why = f"{why} would_retable".strip()  # T3-120: on이었으면 다음 후보 표로 한 번 더 물었을 턴
        # 턴은 마지막으로 시도한 표에서 끝난다. 평가 하네스도 "마지막 summarize_stat 호출"을 이 턴의 표·답으로 채점한다.
        return {"attempts": attempts, "stat": stat, "table_key": key,
                "trace": step(state, "answer", answer.outcome, "phase1", why)}

    def retable(stat: StatOutput | None, state: AgentState) -> bool:
        """T3-120 RETABLE: 첫 표가 "묻는 칸이 표에 없다"로 거절됐고 검색 후보에 아직 묻지 않은 표가 있는가."""
        first = state["attempts"][0]["key"] if state["attempts"] else ""
        # 여러 표를 함께 물은 턴("A+B")은 제외: 그 첫 표 하나로 다시 묻는 것은 R1이 막는 경로다(12/8 리뷰)
        return (check_final(stat) == "refused:cell_lacking" and len(state["attempts"]) == 1 and "+" not in first
                and next_table(state) is not None)

    def after_statistics(state: AgentState) -> str:
        last = state["attempts"][-1]
        if last["outcome"] == "answered":
            return "chart"
        mismatch = last["outcome"] == "refused" and last["reason"] in TABLE_MISMATCH
        if mismatch and calc_refused(state["stat"].answer if state.get("stat") else None):
            return "finalize"  # T3-109 S2 계산 거절: 표 문제가 아니라 다른 표·재검색으로 풀리지 않는다
        if check_retable == "on" and retable(state.get("stat"), state):
            return "statistics"  # T3-120 RETABLE: 이 표에 묻는 칸이 없다 → 다음 후보 표로 한 번 더
        if mismatch and state.get("carried_over") and not state.get("fallback_searched"):
            return "candidates"  # 이월 턴: 직전 표에 그 지역·기간이 없음 → 다시 쓴 문장으로 검색 (candidates_node)
        if check_refused(state.get("stat")):
            return "finalize"  # T3-120 R1: 실전 1 검사가 거절한 답(문구가 아니라 span으로 알아봄) — 다른 후보 표로 넘기지 않는다(이월 턴의 재검색은 위에서 그대로)
        retry = mismatch and len(state["attempts"]) <= alt_table_budget and next_table(state) is not None
        return "statistics" if retry else "finalize"

    def chart_node(state: AgentState, config: RunnableConfig) -> dict:
        """차트를 요청했으면 make_chart 툴(요청 종류), 아니면 실전 1이 준 차트를 그대로 그린다."""
        if state["chart_only"]:  # 숫자는 직전 답 그대로, 차트만 다시
            spec, key = state.get("active_chart"), state.get("active_table")
        else:
            spec, key = state["stat"].chart, state["table_key"]
        if not state["chart_requested"]:
            return {"chart": chart_payload(spec)}
        args = {"table_key": key, "chart": spec.model_dump(mode="json") if spec else None,
                "chart_type": state.get("chart_type")}
        out = call_tool(make_chart, args, config).artifact
        return {"chart": out["chart"], "chart_note": out["note"]}

    def after_chart(state: AgentState) -> str:
        return "finalize" if state["chart_only"] else "review"

    def review_node(state: AgentState, config: RunnableConfig) -> dict:
        """코드 검수(review_answer 툴, T3-70): 답이 chatTemplate(실전 1 답 + 출처 줄)을 따르는가, 요청한 차트가 그려졌는가."""
        answer = state["stat"].answer
        args = {"text": answer.text, "source": answer.source.model_dump(mode="json") if answer.source else None,
                "numbers_verified": answer.numbers_verified, "numbers_origin": answer.numbers_origin,
                "chart_drawn": state.get("chart") is not None,
                "chart_available": state["stat"].chart is not None}
        if composite or state.get("route") == "multi_table":  # T3-100: 질문이 요구한 연도·표를 답이 다 덮었는가(코드). 덜 덮었으면 review가 밝힌다
            last = (state.get("attempts") or [{}])[-1].get("key") or state["table_key"] or ""
            asked = state.get("resolved_question") or state["question"]
            args.update(coverage.check(asked, answer, [k for k in last.split("+") if k]))
        got = call_tool(review_answer, args, config).artifact
        made = {"answer_text": got["text"], "review": got["review"],
                "trace": step(state, "review", "pass" if got["ok"] else "fixed", "code", got["thought"])}
        spans = state["stat"].spans
        if reasons := compose_reasons(spans):  # T3-117: 실전 1이 답 문장을 돌려보낸 이유(강등 사유)
            made["trace"] = [*made["trace"], {"step": "compose_check", "action": "sent_back", "by": "phase1",
                                              "thought": " / ".join(reasons)[:600]}]
        dumped = answer.model_dump(mode="json")
        if answer.outcome != "answered":
            return made
        if key_judge is not None:  # 12/3 QA: 화면의 핵심 수치. T3-132: 최종 답을 본 이 선택이 실전 1의 사전 선택보다 먼저다
            asked = state.get("resolved_question") or state["question"]
            key = call_tool(pick_key_fact, {"question": asked, "answer": dumped}, config).artifact
            made["key_fact_id"] = key["fact_id"]
            made["trace"] = [*made["trace"], {"step": "key_fact", "action": key["fact_id"] or "first", "by": key["by"],
                                              "thought": key["thought"]}]
        if not made.get("key_fact_id") and (picked := picked_key(spans, dumped)):  # T3-117: 실전 1이 답 문장 전에 고른 값
            made["key_fact_id"] = picked
            made["trace"] = [*made["trace"], {"step": "key_fact", "action": picked, "by": "phase1",
                                              "thought": "답 문장 전에 고른 핵심 수치(answer_pick)"}]
        return made

    def finalize_node(state: AgentState, config: RunnableConfig) -> dict:
        """outcome과 답 메시지를 정한다. 답한 표는 다음 턴의 "그 표"(active_table)가 되고, 해석된 질문과 차트 데이터는
        다음 턴의 이월·차트 요청에 쓰인다(active_question · active_chart). 쓰이지 않은 미리 검색은 여기서 끝나기를
        기다렸다 버린다(그 검색 span이 다음 턴 기록에 섞이지 않게)."""
        search_steps.settle(config)
        if state.get("intent") == "template":
            return {"outcome": "refused", "messages": [AIMessage(TEMPLATES[state["template"]])]}
        # 이해 단계 되묻기 · 재작성 2회 불충분. 검색 거절 뒤 재작성(researched)은 되묻기가 아니라 아래 검색 거절로 끝낸다(T3-103)
        if state.get("intent") in ("clarify", "rewrite") and not state.get("researched"):
            if (region := state.get("region_clarify")) and state.get("intent") == "clarify":
                # T3-114: 지역 오타 되묻기(코드 고정 문장). 원 질문은 오타가 든 그 문장이다
                return {"outcome": "clarify", "pending_clarify": region.get("question") or state["question"],
                        "messages": [AIMessage(region_clarify_text(region["unclear"], region.get("guess")))]}
            return {"outcome": "clarify", "pending_clarify": state.get("clarify_question") or state["question"],
                    "messages": [AIMessage(clarify_text(state.get("missing") or []))]}
        stat: StatOutput | None = state.get("stat")
        if (results := state.get("sub_results")) is not None:  # 멀티쿼리 턴: 하위 답을 순서대로 잇는다
            parts = [r["text"] for r in results]
            if (combined := state.get("combined")) is not None:
                parts.append(combine_text(combined))
            answered = [r for r in results if r["outcome"] == "answered"]
            outcome = "answered" if answered else results[0]["outcome"]
            update = {"outcome": outcome, "messages": [AIMessage("\n\n".join(parts))]}
            if stat is not None:
                # T3-123: 답한 하위 질문과 그 표를 남긴다(다음 턴 이어 묻기가 고를 대상)
                subs = [{"question": r["question"], "table_key": r["table_key"]} for r in answered]
                update.update(active_table=state["table_key"], active_question=state["resolved_question"],
                              active_chart=stat.chart, active_multi=bool(state.get("multi_answered")), active_place=None,
                              active_subs=subs if state.get("multi_answered") else None)
            return update
        if state["chart_only"]:  # 차트만 다시 그린 턴: 대화 상태(표·질문·차트)는 그대로 둔다
            if state.get("chart") is None:
                return {"outcome": "failed", "messages": [AIMessage(state.get("chart_note") or "")]}
            name = CHART_NAMES.get(state.get("chart_type") or "", "차트")
            text = f"직전 답을 {name}로 다시 그렸어요." + (f" {state['chart_note']}" if state.get("chart_note") else "")
            return {"outcome": "answered", "messages": [AIMessage(text)]}
        if stat is None:  # 실전 1까지 가지 못함: 검색 거절, 또는 넘길 표 없음
            out: SearchOutput = state["search"]
            # 질문은 다음 턴 이어 묻기("그럼 2020년부터는?")의 문맥으로 남기고, 표는 비운다: 거절 뒤에 더 오래된 성공 턴의
            # 표·차트로 암묵적으로 되돌아가지 않게 한다. 그 표를 다시 쓰려면 새로 검색한다
            forget = {"active_question": state.get("resolved_question") or state["question"], "active_table": None,
                      "active_chart": None, "active_multi": False, "active_place": None, "active_subs": None}
            if out.route == "refuse":
                return {**forget, "outcome": "refused", "messages": [AIMessage(out.refusal_text or "")]}
            return {**forget, "outcome": "failed", "messages": [AIMessage(NO_TABLE_TEXT)]}
        # T3-123: 표 여러 개를 함께 읽어 답한 턴(multi_table·composite)도 표마다 하위 질문 자리를 남겨, 다음 이어 묻기가
        # 직전 multi처럼 표를 고르게 한다(active_multi = True → 이어 묻기를 다시 나눔, T3-101)
        last = state["attempts"][-1] if state.get("attempts") else {}
        subs = (table_subs(stat, last["key"].split("+"))
                if "+" in str(last.get("key")) and stat.answer.outcome == "answered" else None)
        return {"outcome": stat.answer.outcome, "active_table": state["table_key"],
                "active_question": state.get("resolved_question") or state["question"],
                "active_chart": stat.chart if stat.chart is not None else None,
                "active_multi": bool(state.get("multi_answered") or subs), "active_subs": subs,
                "active_place": answer_place([f.model_dump() for f in stat.answer.result.facts],
                                              state.get("key_fact_id"),
                                              [p.fact_id for p in stat.answer.parts if getattr(p, "fact_id", None)]),
                "messages": [AIMessage(state.get("answer_text") or stat.answer.text)]}

    def finalize_and_remember(state: AgentState, config: RunnableConfig) -> dict:
        """finalize + 이번 주제 질문들(topic_questions) 갱신(T3-108). finalize의 return 7곳을 한 곳에서 거친다."""
        return remember_topic(state, finalize_node(state, config))

    graph = StateGraph(AgentState)
    graph.add_node("understand", understand_node)
    graph.add_node("rewrite", rewrite_node)
    graph.add_node("candidates", candidates_node)
    graph.add_node("plan", plan_node)
    graph.add_node("search", search_node)
    graph.add_node("rewrite_after_search", research_node)
    graph.add_node("statistics", statistics_node)
    graph.add_node("sub_search", sub_search)
    graph.add_node("multi_join", multi_join)
    graph.add_node("sub_answer", sub_answer)
    graph.add_node("multi_merge", multi_merge)
    graph.add_node("chart", chart_node)
    graph.add_node("review", review_node)
    graph.add_node("finalize", finalize_and_remember)
    graph.add_edge(START, "understand")
    graph.add_conditional_edges("understand", after_understand,
                                ["finalize", "rewrite", "chart", "sub_search", "multi_join", "statistics", "candidates"])
    graph.add_conditional_edges("rewrite", after_rewrite, ["candidates", "rewrite", "finalize"])
    graph.add_conditional_edges("candidates", after_candidates, ["plan", "search"])
    graph.add_conditional_edges("plan", after_plan, ["sub_search", "multi_join", "search"])
    graph.add_conditional_edges("search", after_search, ["statistics", "rewrite_after_search", "finalize"])
    graph.add_edge("rewrite_after_search", "rewrite")
    graph.add_edge("sub_search", "multi_join")
    graph.add_conditional_edges("multi_join", send_answers, ["sub_answer", "chart", "finalize"])
    graph.add_edge("sub_answer", "multi_merge")
    graph.add_edge("multi_merge", "finalize")
    graph.add_conditional_edges("statistics", after_statistics, ["statistics", "candidates", "chart", "finalize"])
    graph.add_conditional_edges("chart", after_chart, ["review", "finalize"])
    graph.add_edge("review", "finalize")
    graph.add_edge("finalize", END)
    # T3-126: 하위 질문 워커를 동시에 몇 개 돌릴지(AGENT_SUB_WORKERS). 그래프의 다른 슈퍼스텝은 노드가 하나라 영향 없음
    return graph.compile(checkpointer=checkpointer).with_config(max_concurrency=sub_workers)
