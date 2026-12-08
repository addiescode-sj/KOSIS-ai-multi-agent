"""툴이 그래프 노드 안에서 돌 때 지켜야 할 실행 문맥 규칙 (T3-23, T3-118).

1. stream_writer(): 노드 진행 이벤트를 SSE로 내보내는 LangGraph writer. 그래프 밖(단위 테스트에서 툴만 직접
   부를 때 등)에서는 None을 돌려줘서, 호출하는 쪽이 `if writer:` 한 줄로 건너뛸 수 있게 한다.
2. without_checkpointer(): 실전 1·2는 각자 compile된 LangGraph 그래프를 안에서 돌린다. 노드 안에서 그런 그래프를
   부르면 LangGraph가 부모 실행 config를 물려줘서, 부모 checkpointer가 안쪽 그래프 상태까지 저장한다
   (plans/agent-graph-refactor.md P7). scratchpad 실험으로 확인한 결과, 안쪽 상태가 `<노드>:<id>` 네임스페이스로
   체크포인트에 쌓였다. 실전 2 SearchState(Document 목록)와 실전 1 StatState를 대화마다 저장할 이유는 없으므로,
   checkpointer 키 하나만 뺀 config로 안쪽 그래프를 부른다. 콜백(OTel span)과 stream writer는 그대로 남는다.
3. fan_out()·call_order() (T3-118): 서로 기대지 않는 작업(질의 분해의 하위 질문)을 스레드로 동시에 돌린다. 툴 호출마다
   "부른 순서" 키를 매겨 span에 남기므로, 동시에 돌아 시작 시각이 뒤섞여도 평가는 하위 질문 순서로 호출을 읽는다.
"""

from __future__ import annotations

import contextvars
import itertools
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager
from typing import Any, TypeVar

from langchain_core.runnables.config import ensure_config, var_child_runnable_config
from langgraph.config import get_stream_writer

T = TypeVar("T")

# 툴 config metadata와 span 속성의 이름. 값 = 정수 목록, 목록끼리 비교한 순서가 "부른 순서"다(evals/runners/agent.py가 정렬에 씀)
CALL_ORDER = "kosis.call.order"
# 프로세스 하나의 번호 줄. 순차 호출도 fan_out 묶음 번호도 이 줄에서 받아서, 목록 비교의 첫 원소가 같은 시간축에 놓인다
_COUNTER = itertools.count()
# fan_out 작업 안이면 (묶음 번호, 작업 번호). 그 작업의 호출은 이 접두어 뒤에 번호를 붙여, 작업 번호(= 하위 질문 순서)가 먼저 비교된다
_PREFIX: contextvars.ContextVar[tuple[int, ...]] = contextvars.ContextVar("kosis_call_prefix", default=())

# LangGraph가 하위 그래프에 checkpointer를 물려줄 때 쓰는 configurable 키 (langgraph 1.x의
# langgraph._internal._constants.CONFIG_KEY_CHECKPOINTER와 같은 값). 내부 모듈을 import하지 않으려고 문자열로 둔다.
# tests/test_agent_graph.py가 "안쪽 그래프 상태가 저장되지 않는다"를 확인하므로, langgraph를 올려 이름이 바뀌면 그 테스트가 깨진다.
CHECKPOINTER_KEY = "__pregel_checkpointer"


def stream_writer() -> Callable[[Any], None] | None:
    """지금 실행 중인 그래프의 custom stream writer. 그래프 밖이면 None."""
    try:
        return get_stream_writer()
    except (RuntimeError, KeyError):  # 그래프 밖에서 툴을 직접 부른 경우 (config가 있으면 KeyError: API 툴 엔드포인트)
        return None


@contextmanager
def without_checkpointer() -> Iterator[None]:
    """이 블록 안에서 부르는 그래프는 부모 checkpointer를 물려받지 않는다. 나머지 config(콜백·writer)는 그대로."""
    config = ensure_config()  # 지금 문맥의 config (그래프 밖이면 빈 기본값)
    configurable = {k: v for k, v in config.get("configurable", {}).items() if k != CHECKPOINTER_KEY}
    token = var_child_runnable_config.set({**config, "configurable": configurable})
    try:
        yield
    finally:
        var_child_runnable_config.reset(token)  # 블록이 끝나면 원래 config로 돌려놓는다


def call_order() -> list[int]:
    """이번 툴 호출의 순서 키. 순차 호출은 [n], fan_out 작업 i 안의 호출은 [묶음, i, n].

    묶음 번호는 fan_out을 부른 스레드가 작업을 띄우기 전에 받으므로, fan_out 앞의 호출 < 작업들의 호출 < fan_out 뒤의 호출이다."""
    return [*_PREFIX.get(), next(_COUNTER)]


def _run_as(prefix: tuple[int, ...], task: Callable[[], T]) -> T:
    _PREFIX.set(prefix)  # 이 작업 전용으로 복사한 Context 안이라 다른 작업·부른 스레드에 새지 않는다
    return task()


def fan_out(tasks: list[Callable[[], T]], workers: int) -> list[T]:
    """작업들을 동시에 돌려 결과를 작업 순서대로 돌려준다. workers <= 1이거나 작업이 하나면 지금 스레드에서 차례로 돈다.

    - 작업마다 지금 Context를 새로 복사해 넘긴다: LangGraph config·stream writer·콜백 부모·without_checkpointer가 그대로 보이고,
      한 Context를 두 스레드가 같이 run하는 RuntimeError가 없다.
    - 모든 작업이 끝난 뒤에 돌아온다. 작업 하나가 예외를 내도 나머지를 기다렸다가, 작업 순서로 첫 예외를 다시 던진다
      (span이 턴 뒤에 닫히거나 진행 이벤트가 노드 반환 뒤에 오지 않게).
    """
    if workers <= 1 or len(tasks) <= 1:
        return [task() for task in tasks]
    batch = (*_PREFIX.get(), next(_COUNTER))
    # ponytail: 부를 때마다 풀을 만든다(턴당 두 번, 스레드 몇 개). 호출이 잦아지면 모듈 풀 하나로
    with ThreadPoolExecutor(max_workers=min(workers, len(tasks)), thread_name_prefix="kosis-fan-out") as pool:
        futures = [pool.submit(contextvars.copy_context().run, _run_as, (*batch, i), task)
                   for i, task in enumerate(tasks)]
        wait(futures)
    return [future.result() for future in futures]
