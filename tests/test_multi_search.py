"""T3-73 지표별 검색: 지표별 문장 검사(queries.checked_parts)와 후보 합치기(SearchSteps.merge).

오프라인 테스트다. 문장과 표 키는 모두 이 테스트를 위해 새로 쓴 것이다(평가 골든 아님). 확인하는 것:
- 지표별 문장은 2~3개일 때만 쓰고, 하나라도 원문에 없는 연도 · 숫자 · 지역을 만들면 전부 버린다
- parts=False(기본)면 rewrite_queries 결과 키가 이전과 같다
- 합치기는 지표별 목록부터 번갈아 넣고, 같은 표는 한 번만, 길이는 원래 후보 수를 넘지 않는다
"""

import threading
from collections import OrderedDict
from datetime import date

from langchain_core.documents import Document

from kosis_agent.graph.queries import checked_parts, rewrite_queries
from kosis_agent.graph.react import QueriesPartsStep, QueriesStep
from kosis_agent.retrieval.search_steps import SearchSteps, thread_of
from kosis_rag.parse.node import parse_query
from kosis_rag.schemas.state import SearchState

TODAY = date(2026, 11, 30)
SOURCE = "2022년 서울 초등학교 수가 중학교 수의 몇 배야?"


def parts(values, source=SOURCE):
    return checked_parts(values, source, parse=parse_query, today=TODAY)


def test_parts_kept_when_nothing_new():
    assert parts(["2022년 서울 초등학교 수", "2022년 서울 중학교 수"]) == (
        ["2022년 서울 초등학교 수", "2022년 서울 중학교 수"], None)


def test_parts_dropped_together_only_when_broken_and_flagged_otherwise():
    """T3-113: 개수가 맞지 않거나 한 문장이라도 망가졌으면(form) 전부 버린다. year · region 검사는 기록만 하고 쓴다."""
    assert parts(None) == (None, None)
    assert parts(["2022년 서울 초등학교 수"]) == (None, "count")
    assert parts(["2022년 서울 초등학교 수"] * 2) == (None, "count")  # 같은 문장은 하나로 센다
    assert parts(["2022년 서울 초등학교 수", "서울\n중학교 수"]) == (None, "form")
    flagged = ["2021년 서울 초등학교 수", "2022년 서울 중학교 수"]
    assert parts(flagged) == (flagged, "year")
    flagged = ["2022년 부산 초등학교 수", "2022년 서울 중학교 수"]
    assert parts(flagged) == (flagged, "region")


class FakeJudge:
    def __init__(self, step):
        self.step, self.seen = step, []

    def rewrite_queries(self, question, today, previous=None, **more):
        self.seen.append(more)
        return self.step


def test_rewrite_queries_adds_parts_only_when_asked():
    step = QueriesPartsStep(thought="t", search_query=SOURCE,
                            search_parts=["2022년 서울 초등학교 수", "2022년 서울 중학교 수"])
    judge = FakeJudge(step)
    got = rewrite_queries(SOURCE, judge=judge, parse=parse_query, today=TODAY, parts=True)
    assert got["search_parts"] == step.search_parts and got["parts_flagged"] is None
    assert judge.seen == [{"parts": True}]
    plain = FakeJudge(QueriesStep(thought="t", search_query=SOURCE))
    got = rewrite_queries(SOURCE, judge=plain, parse=parse_query, today=TODAY)
    assert "search_parts" not in got and plain.seen == [{}]


def steps_with(**lists):
    steps = SearchSteps.__new__(SearchSteps)
    steps.split, steps._lock, steps._pending, steps._parts = True, threading.Lock(), OrderedDict(), OrderedDict()
    for question, keys in lists.items():
        docs = [Document(page_content=k, metadata={"key": k}) for k in keys]
        steps._keep(question, None, SearchState(question=question, docs=docs))
    return steps


def test_merge_round_robin_and_cap():
    steps = steps_with(Q=list("abcdefghij"), p1=list("xbyzw"), p2=list("aqrst"))
    assert steps.merge("Q", ["p1", "p2"], None) == 6
    state = steps._pending[(thread_of(None), "Q")]
    assert [d.metadata["key"] for d in state.docs] == list("xabqyrczsd")
    assert len(steps._pending) == 1  # 지표별 후보는 꺼내 썼다


def test_merge_without_parts_changes_nothing():
    steps = steps_with(Q=list("abc"))
    assert steps.merge("Q", ["없는 문장"], None) == 0
    assert [d.metadata["key"] for d in steps._pending[(thread_of(None), "Q")].docs] == list("abc")
