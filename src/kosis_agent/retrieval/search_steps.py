"""실전 2 검색을 두 몫으로 나눠 돈다 (T3-60, T3-09 실험 S3·S4에서 옮김). phase2 submodule은 고치지 않는다.

    retrieve_candidates 툴: parse → condition → [embed] → 목록들 → fuse → [rerank1]   — LLM 없음, 후보만
    search_tables 툴:       [rerank2(Qwen)] → gate → to_output                     — 고르기·거절

phase2 graph/search.graph_nodes의 노드(이름·함수)를 그대로 써서 작은 그래프 둘로 묶는다. 연결은 add_search_edges와 같다
(목록 dense·BM25·질문 색인은 병렬, fuse가 모두 기다림). 그래서 둘을 이어 돌면 run_search와 같은 결과이고, 검색 노드
trace 항목(SSE 노드 이벤트)과 SearchOutput.spans도 기존과 같다. T3-70부터 후보 몫도 툴(retrieve_candidates)이라
`execute_tool retrieve_candidates` span 아래에서 돈다. evals의 retrieve_ms는 search_tables 툴 span 시간만 더하므로
검색 시간에서 후보 몫이 빠진다. 지연 비교는 턴 전체 시간으로 한다.

후보 몫의 중간 상태는 보관함에 (대화 thread_id, 질문)으로 둔다. search_tables 툴이 그것을 꺼내 rerank2·gate를 마저
돈다. 그래서 툴 인자는 기존처럼 question 하나이고, 툴 결과도 기존과 같은 SearchOutput이다. 보관함에 없으면(후보 몫 없이
search_tables만 부른 경우) 툴이 처음부터 다 돈다.

미리 검색: understand가 판단(Qwen)을 시작할 때 retrieve_candidates 툴을 미리 검색 표시로 옆 스레드에서 부른다(T3-70:
미리 검색도 툴 호출로 남는다). candidates 노드가 같은 질문이면 그 결과를 기다려 쓰고(툴을 다시 부르지 않음 = 같은 질문의
검색은 호출 1회), 다른 질문(재작성·이월)이면 툴을 다시 부른다. 쓰이지 않은 미리 검색은 finalize에서 끝나기를 기다렸다
버린다(검색 span이 다음 턴 기록으로 넘어가지 않게). 그 호출은 턴 기록에 남고, 평가가 버려진 미리 검색(낭비)으로 센다.
미리 검색은 stream 이벤트를 바로 내지 않고 candidates 노드가 쓸 때 한꺼번에 낸다(턴이 끝난 뒤 writer를 부르지 않게).

검색 모듈이 SearchModule이 아니면(테스트 가짜: stream만 있음) 나누지 않고 search.stream 전체를 툴에서 한 번 돈다.
"""

from __future__ import annotations

import contextvars
import logging
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from langgraph.graph import END, START, StateGraph

from kosis_agent.retrieval.search import stream_search
from kosis_agent.runtime import stream_writer, without_checkpointer
from kosis_rag.api import to_output
from kosis_rag.graph.search import graph_nodes
from kosis_rag.schemas.io import SearchOutput
from kosis_rag.schemas.state import SearchState

log = logging.getLogger("kosis.search.steps")
KEEP = 64  # 보관함 크기: 꺼내지 않은 중간 상태가 쌓이지 않게


def thread_of(config: dict | None) -> str:
    return str(((config or {}).get("configurable") or {}).get("thread_id") or "")


def split_graphs(nodes: dict) -> tuple[Any, Any]:
    """graph_nodes를 후보 그래프(parse → condition → [embed] → 목록들 → fuse → [rerank1])와
    고르기 그래프([rerank2] → gate)로 나눠 compile한다. 연결 규칙은 phase2 add_search_edges와 같다."""
    branches = [name for name in nodes if name.startswith("retrieve_")]
    fan_out = "embed" if "embed" in nodes else "condition"

    a = StateGraph(SearchState)
    for name in ("parse", "condition", "embed", *branches, "fuse", "rerank1"):
        if name in nodes:
            a.add_node(name, nodes[name])
    a.add_edge(START, "parse")
    a.add_edge("parse", "condition")
    if fan_out == "embed":
        a.add_edge("condition", "embed")
    for name in branches:
        a.add_edge(fan_out, name)
    a.add_edge(branches, "fuse")
    last = "rerank1" if "rerank1" in nodes else "fuse"
    if last == "rerank1":
        a.add_edge("fuse", "rerank1")
    a.add_edge(last, END)

    b = StateGraph(SearchState)
    line = [name for name in ("rerank2", "gate") if name in nodes]
    for name in line:
        b.add_node(name, nodes[name])
    for x, y in zip([START, *line], [*line, END]):
        b.add_edge(x, y)
    return a.compile(), b.compile()


class SearchSteps:
    """검색 모듈 하나를 후보·고르기 몫으로 나눠 부르는 어댑터. build_graph가 한 번 만들어 노드·툴에 넘긴다."""

    def __init__(self, search: Any):
        self.search = search
        resources = getattr(search, "resources", None)
        self.split = resources is not None and callable(getattr(search, "k", None))
        if self.split:
            self.k = search.k(None)
            self.candidates_graph, self.pick_graph = split_graphs(graph_nodes(resources, k=self.k))
        self._pending: OrderedDict[tuple[str, str], SearchState] = OrderedDict()
        self._prefetched: dict[tuple[str, str], Future] = {}
        # T3-100: merge가 합친 지표별 후보 목록의 표 키(지표 순서). search 노드가 꺼내 지표마다 표를 고른다
        self._parts: OrderedDict[tuple[str, str], list[list[str]]] = OrderedDict()
        self._pool: ThreadPoolExecutor | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------ 안쪽 실행

    def _run(self, graph: Any, state: SearchState, emit: bool = True) -> SearchState:
        """작은 검색 그래프 하나를 돈다. 노드가 끝날 때마다 (이름, trace 항목)을 흘려보낸다(기존 stream_search와 같음).
        emit=False(미리 검색)면 흘려보내지 않는다."""
        writer = stream_writer() if emit else None
        final: dict = {}
        inp = {name: getattr(state, name) for name in SearchState.model_fields}
        with without_checkpointer():
            for mode, chunk in graph.stream(inp, stream_mode=["updates", "values"]):
                if mode == "values":
                    final = chunk
                elif writer:
                    for name, update in chunk.items():
                        writer((name, update["trace"][name]))
        return SearchState.model_validate(final)

    # ------------------------------------------------------------ 후보 · 고르기

    def prefetch(self, question: str, config: dict | None, start: Callable[[], SearchState | None]) -> None:
        """understand 판단과 동시에 후보 몫을 옆 스레드에서 미리 돌린다(기다리지 않음).

        start = retrieve_candidates 툴을 미리 검색 표시(PREFETCH)로 부르는 함수(T3-70: 미리 검색도 툴 호출로 남는다).
        콜백(span)은 지금 노드 아래로 열린다."""
        if not self.split:
            return
        with self._lock:
            if self._pool is None:
                self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="kosis-prefetch")
            run = contextvars.copy_context().run
            self._prefetched[(thread_of(config), question)] = self._pool.submit(run, start)

    def use_prefetched(self, question: str, config: dict | None = None) -> bool:
        """같은 질문을 미리 찾아 뒀으면 끝나기를 기다려 보관함에 옮기고 True(retrieve_candidates를 다시 부르지 않음).
        미리 찾은 것이 없거나 실패했으면 False(candidates 노드가 툴을 부른다)."""
        with self._lock:
            future = self._prefetched.pop((thread_of(config), question), None)
        if future is None:
            return False
        try:
            state = future.result()
        except Exception as error:  # noqa: BLE001 - 미리 검색 실패: candidates 노드가 다시 찾는다
            log.warning("prefetch failed, searching again: %s: %s", type(error).__name__, error)
            return False
        if state is None:
            return False
        if writer := stream_writer():  # 미리 검색이 미뤄 둔 진행 이벤트를 이제 낸다
            for name, entry in state.trace.items():
                writer((name, entry))
        self._keep(question, config, state)
        return True

    def settle(self, config: dict | None = None) -> None:
        """턴 끝: 이 대화에서 쓰이지 않은 미리 검색이 끝나기를 기다렸다 버린다."""
        thread = thread_of(config)
        with self._lock:
            keys = [key for key in self._prefetched if key[0] == thread]
            futures = [self._prefetched.pop(key) for key in keys]
        for future in futures:
            try:
                future.result()
            except Exception:  # noqa: BLE001 - 버리는 결과
                pass

    def collect(self, question: str, config: dict | None = None, prefetch: bool = False) -> SearchState | None:
        """후보 몫(retrieve_candidates 툴 안): 후보까지 돌린다. 미리 검색이 아니면 보관함에 둔다(search_tables가 꺼냄).
        나누지 않는 모듈이면 아무것도 하지 않고 None(search_tables 툴이 전체를 돎)."""
        if not self.split:
            return None
        state = self._run(self.candidates_graph, SearchState(question=question), emit=not prefetch)
        if not prefetch:
            self._keep(question, config, state)
        return state

    def _keep(self, question: str, config: dict | None, state: SearchState) -> None:
        with self._lock:
            self._pending[(thread_of(config), question)] = state
            while len(self._pending) > KEEP:
                self._pending.popitem(last=False)

    def take(self, question: str, config: dict | None = None) -> SearchState | None:
        with self._lock:
            return self._pending.pop((thread_of(config), question), None)

    def merge(self, question: str, parts: list[str], config: dict | None = None) -> int:
        """T3-73 지표별 검색: 보관함의 parts 후보를 꺼내 question 후보와 번갈아 합쳐 question 자리에 다시 둔다.

        순서는 지표별 목록을 먼저 돌아가며 한 개씩, 그다음 원래 질문 목록 한 개(round-robin). 같은 표는 처음 나온 자리만
        남긴다. 길이는 원래 질문 후보 수를 넘지 않는다(2차 리랭커 입력 크기가 그대로다). 2차 리랭커와 gate는 합친 후보를
        원래 질문으로 판단한다. 돌려주는 값 = 합친 후보 가운데 지표별 검색에서만 나온 표의 수(0이면 달라진 것이 없다).
        보관함에 question 후보가 없거나 나누지 않는 모듈이면 아무것도 하지 않는다."""
        if not self.split:
            return 0
        with self._lock:
            main = self._pending.get((thread_of(config), question))
            extra = [self._pending.pop((thread_of(config), p), None) for p in parts if p != question]
        lists = [s.docs for s in extra if s is not None]
        if main is None or not lists:
            return 0
        with self._lock:  # T3-100: 지표별 목록의 키를 남긴다(합친 뒤에는 어느 표가 어느 지표에서 왔는지 알 수 없다)
            self._parts[(thread_of(config), question)] = [[d.metadata.get("key") for d in docs] for docs in lists]
            while len(self._parts) > KEEP:
                self._parts.popitem(last=False)
        own = {d.metadata.get("key") for d in main.docs}
        merged, seen = [], set()
        for row in range(max(len(docs) for docs in [*lists, main.docs])):
            for docs in [*lists, main.docs]:
                if row < len(docs) and (key := docs[row].metadata.get("key")) not in seen:
                    seen.add(key)
                    merged.append(docs[row])
        merged = merged[:len(main.docs)]
        self._keep(question, config, main.model_copy(update={"docs": merged}))
        return sum(d.metadata.get("key") not in own for d in merged)

    def peek(self, question: str, config: dict | None = None, n: int = 5) -> list[str]:
        """T3-102: 보관한 후보(1차 리랭커 순위)의 앞 n개 표 키. 꺼내지 않는다(search_tables가 그대로 쓴다). 없으면 []."""
        with self._lock:
            state = self._pending.get((thread_of(config), question))
        return [d.metadata.get("key") for d in state.docs[:n]] if state is not None else []

    def part_keys(self, question: str, config: dict | None = None) -> list[list[str]]:
        """T3-100: merge가 남긴 지표별 후보 키 목록을 꺼낸다(한 번만). 없으면 []."""
        with self._lock:
            return self._parts.pop((thread_of(config), question), [])

    def rerank_and_gate(self, question: str, config: dict | None = None) -> SearchOutput:
        """고르기 몫(search_tables 툴 안): 보관한 후보에 rerank2 → gate → to_output. 후보가 없으면 처음부터 돈다."""
        if not self.split:
            return stream_search(self.search, question)
        state = self.take(question, config)
        if state is None:
            state = self._run(self.candidates_graph, SearchState(question=question))
        return to_output(self._run(self.pick_graph, state), self.k)
