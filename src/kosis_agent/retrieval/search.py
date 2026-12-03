"""search_tables · retrieve_candidates 툴: 실전 2 검색 모듈(kosis_rag.api.SearchModule)을 LangChain 툴로 감싼다 (T3-23, T3-70).

실전 2 검색 그래프(parse → condition → [embed] → retrieve_* → fuse → [rerank1] → [rerank2] → gate)는 고치지 않는다.
SearchSteps를 넘기면(T3-60) 메인 그래프 candidates 노드가 rerank1까지 먼저 돌려 둔 후보에 rerank2 → gate만 돈다
(search_steps.py). 넘기지 않으면 한 번에 부른다. 검색 알고리즘이 실전 2 어디에 있는지는 같은 폴더 README.md에 정리했다.

툴 계약 (evals/evaluators/agent.py가 읽는 형태):
- 인자: question
- content: SearchOutput JSON. 하네스는 이 안의 route == "refuse"로 거절을, picked[0].key로 상태(표)를 읽는다.
- artifact: SearchOutput 객체. 노드가 꺼내 AgentState["search"]에 둔다.
response_format="content_and_artifact"라서 ToolCall 형태로 부르면 ToolMessage(content, artifact)가 돌아온다.
ReAct의 ToolNode도 같은 방식으로 부르므로, T3-07에서 이 툴을 그대로 쓴다.
T3-61: 2차 프롬프트가 v4m이면(STAGE2_PROMPT, 실전 2 T2-47) 실전 2가 rerank2 trace에 멀티표 판단 stage2_together를
남긴다. together_keys()가 그것을 다시 검사해 statistics 노드에 넘긴다. v4에서는 그 키가 없다.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool

from kosis_agent.observability.tracing import STAGE2_MODEL
from kosis_agent.runtime import stream_writer, without_checkpointer
from kosis_rag.schemas.io import SearchInput, SearchOutput

if TYPE_CHECKING:
    from kosis_agent.retrieval.search_steps import SearchSteps


TOGETHER_FIELD = "stage2_together"  # 실전 2 rerank2 trace의 멀티표 판단 (T2-47, 표 키 목록)
MAX_TOGETHER = 3  # 실전 1이 한 번에 읽는 표 수 상한 (StatInput.tables, T1-30)


def together_keys(out: SearchOutput | None) -> list[str]:
    """실전 1에 함께 넘길 표 키 (2~3개), 아니면 [] (T3-61).

    실전 2가 이미 검사했지만 여기서 다시 본다: 검색이 found이고, 키가 모두 picked 안에 있고, 2~3개이고 서로 다르다.
    표 키는 실전 2 결과 안에서만 나온다(표 ID 보존 원칙).
    """
    if out is None or out.route != "found":
        return []
    span = next((s for s in out.spans if s.get("node") == "rerank2"), None)
    keys = list((span or {}).get(TOGETHER_FIELD) or [])
    picked = {c.key for c in out.picked}
    if not 2 <= len(keys) <= MAX_TOGETHER or len(set(keys)) != len(keys) or not set(keys) <= picked:
        return []
    return keys


def operand_keys(out: SearchOutput | None, part_lists: list[list[str]]) -> list[str]:
    """지표(피연산자)마다 표 하나씩, 2~3개면 그 목록, 아니면 [] (T3-100).

    part_lists = 지표별 검색의 후보 키 목록(search_steps.merge가 기록). 2차 리랭커 결과의 순서(picked → candidates) 안에서
    지표마다 그 지표 목록에 든 가장 앞선 표를 고른다. 표 키는 실전 2 결과 안에서만 나온다(표 ID 보존 원칙).
    한 지표라도 고르지 못하면 [](덜 찾은 표로 다중 표 계산을 시도하지 않음)."""
    if out is None or out.route != "found" or not 2 <= len(part_lists) <= MAX_TOGETHER:
        return []
    ranked = list(dict.fromkeys(c.key for c in [*out.picked, *out.candidates]))
    chosen: list[str] = []
    for part in part_lists:
        key = next((k for k in ranked if k in part and k not in chosen), None)
        if key is None:
            return []
        chosen.append(key)
    return chosen


def stream_search(search: Any, question: str) -> SearchOutput:
    """실전 2 검색 그래프 전체를 한 번 돈다. 노드가 끝날 때마다 (노드 이름, trace 항목)을 stream writer로 내보낸다."""
    writer = stream_writer()
    out: SearchOutput | None = None
    with without_checkpointer():  # 실전 2 SearchState를 대화 체크포인트에 쌓지 않는다 (runtime.py 참고)
        for name, value in search.stream(SearchInput(question=question)):
            if name == "output":  # 실전 2 SearchModule.stream의 마지막 항목 = 최종 SearchOutput
                out = value
            elif writer:
                writer((name, value))
    if out is None:  # 실전 2 계약상 일어나지 않지만, None을 그대로 넘기면 노드에서 알아보기 어려운 오류가 난다
        raise RuntimeError("search module stream ended without an output")
    return out


def make_search_tables_tool(search: Any, steps: SearchSteps | None = None) -> BaseTool:
    """실전 2 검색 모듈을 감싼 search_tables 툴을 만든다.

    In: search = kosis_rag.api.SearchModule (테스트에서는 .stream(SearchInput)만 있는 가짜).
        steps = 후보·고르기를 나눠 도는 어댑터(T3-60). 있으면 보관한 후보에 rerank2 → gate만 돈다(없으면 전체).
    Out: search_tables 툴. 실행하면 실전 2 노드가 끝날 때마다 (노드 이름, trace 항목)을 stream writer로 내보낸다.
        이 이벤트는 /chat/stream의 SSE 노드 이벤트가 된다(이벤트 이름·내용은 리팩토링 전과 같음).
    Errors: 실전 2의 예외(벡터 DB 연결 실패, LLMKeyMissing 등)는 그대로 올라간다.
    """

    @tool("search_tables", response_format="content_and_artifact")
    def search_tables(question: str, config: RunnableConfig) -> tuple[dict, SearchOutput]:
        """KOSIS 통계표를 찾는다. route(found | refuse), 고른 표(picked: key·표 이름·기간·출처), 후보(candidates)를 돌려준다."""
        # config는 LangChain이 넣는다(툴 인자 스키마에 없음). 보관한 후보를 대화(thread_id)별로 찾는 데 쓴다
        out = steps.rerank_and_gate(question, config) if steps is not None else stream_search(search, question)
        return out.model_dump(mode="json"), out

    # T3-31: rerank2 trace 항목에는 stage 2 이름(clova 등)만 있어서, chat span의 모델 이름을 툴 metadata로 넘긴다
    stage2 = getattr(getattr(search, "resources", None), "stage2_llm", None)
    if getattr(stage2, "model", None):
        search_tables.metadata = {STAGE2_MODEL: stage2.model}
    return search_tables


PREFETCH = "kosis.prefetch"  # retrieve_candidates 호출 config metadata: understand 판단과 동시에 미리 찾는 호출 (T3-70)
MAX_SHOWN = 10  # 툴 결과에 남기는 후보 키 수 (span 크기)


def make_retrieve_candidates_tool(steps: SearchSteps) -> BaseTool:
    """retrieve_candidates 툴 (T3-70): 실전 2 검색의 후보 몫(parse → condition → [embed] → 목록들 → fuse → [rerank1]).

    T3-60에서 search_tables 밖으로 나눈 몫이다. 그때는 "툴 span이 없어서 extra_call이 생기지 않는다"며 노드 안에 두었다.
    이제 툴이고, 채점은 이 툴을 선택 툴로 본다(불러도 감점 없음, 버려진 미리 검색은 낭비 지표 wasted_candidate_turns로 셈).
    config metadata에 PREFETCH가 있으면 미리 검색이다: 진행 이벤트를 바로 내지 않고 결과를 보관함에 두지 않는다
    (search_steps가 candidates 노드에서 꺼낼 때 낸다). 검색 모듈이 나눠 돌 수 없으면(테스트 가짜) 아무것도 하지 않는다.
    """

    @tool("retrieve_candidates", response_format="content_and_artifact")
    def retrieve_candidates(question: str, config: RunnableConfig) -> tuple[dict, Any]:
        """KOSIS 통계표 후보를 찾는다(질의 해석 → BM25·dense 목록 → 합치기 → 1차 리랭커). 고르기·거절은 search_tables가 한다."""
        prefetch = bool((config.get("metadata") or {}).get(PREFETCH))
        state = steps.collect(question, config, prefetch=prefetch)
        keys = [d.metadata.get("key") for d in state.docs] if state is not None else []
        content = {"question": question, "prefetch": prefetch, "deferred": state is None,
                   "n_candidates": len(keys), "candidates": keys[:MAX_SHOWN]}
        return content, state

    return retrieve_candidates
