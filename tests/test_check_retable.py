"""T3-120 RETABLE(AGENT_CHECK_RETABLE)과 실전 1 검사 거절(check.final refused:*) 뒤 그래프 경로.

오프라인 테스트다. 실전 2는 test_workflow의 가짜 검색, 실전 1은 표 키별 가짜 답이다.
- 검사 거절은 한 표 경로에서도 다른 후보 표로 넘기지 않는다(alt_table_budget가 있어도)
- RETABLE on: refused:cell_lacking인 첫 표 뒤 다음 후보 표로 한 번만 더 묻는다. 다른 거절 종류는 그대로 끝난다
- RETABLE shadow: 다시 묻지 않고 trace 사유에 would_retable만 남긴다
- 이월 턴의 재검색은 검사 거절이어도 예전과 같다
"""

from __future__ import annotations

import pytest

from kosis_agent.graph.answer_checks import check_final, check_refused
from kosis_agent.graph.state import chat_result
from tests.test_answer_checks_graph import CITY_Q, city_count, conversation, run
from tests.test_together import _check_refused
from tests.test_workflow import Search, Stat


def answer_trace(out) -> list[dict]:
    return [t for t in out.get("trace") or [] if t["step"] == "answer"]


def test_check_final_reads_the_phase1_step_span():
    assert check_final(_check_refused("101_A", "no_item")) == "refused:cell_lacking"
    assert check_final(_check_refused("101_A", "no_item", final="pass")) == "pass"
    assert check_final(None) == "" and not check_refused(None)
    assert not check_refused(_check_refused("101_A", "no_item", final="would_refuse:cell"))


def test_a_check_refusal_is_not_retried_on_another_table_even_with_a_budget():
    stat = Stat({"101_A": _check_refused("101_A", "out_of_scope", final="refused:cell"),
                 "101_B": city_count("101_B")})
    r = chat_result(run(Search(["101_A", "101_B"]), stat, CITY_Q, alt_table_budget=1))
    assert [k for _, k in stat.calls] == ["101_A"] and r.outcome == "refused"


def test_retable_on_asks_the_next_candidate_once_after_a_cell_lacking_refusal():
    stat = Stat({"101_A": _check_refused("101_A", "no_item"), "101_B": city_count("101_B")})
    r = chat_result(run(Search(["101_A", "101_B"]), stat, CITY_Q, check_retable="on"))
    assert [k for _, k in stat.calls] == ["101_A", "101_B"]
    assert r.outcome == "answered" and r.attempted_keys == ["101_A", "101_B"]


def test_retable_on_stops_after_one_extra_table():
    stat = Stat({k: _check_refused(k, "no_item") for k in ("101_A", "101_B", "101_C")})
    r = chat_result(run(Search(["101_A", "101_B", "101_C"]), stat, CITY_Q, check_retable="on"))
    assert [k for _, k in stat.calls] == ["101_A", "101_B"] and r.outcome == "refused"


@pytest.mark.parametrize("final", ["refused:cell", "refused:shape", "refused:calculation", "would_refuse:cell"])
def test_retable_on_leaves_other_check_results_alone(final):
    stat = Stat({"101_A": _check_refused("101_A", "out_of_scope", final=final), "101_B": city_count("101_B")})
    chat_result(run(Search(["101_A", "101_B"]), stat, CITY_Q, check_retable="on"))
    assert [k for _, k in stat.calls] == ["101_A"]


def test_retable_shadow_records_would_retable_without_asking_again():
    stat = Stat({"101_A": _check_refused("101_A", "no_item"), "101_B": city_count("101_B")})
    out = run(Search(["101_A", "101_B"]), stat, CITY_Q, check_retable="shadow")
    assert [k for _, k in stat.calls] == ["101_A"] and chat_result(out).outcome == "refused"
    assert answer_trace(out)[-1]["thought"] == "no_item would_retable"


def test_retable_shadow_records_nothing_without_another_candidate():
    stat = Stat({"101_A": _check_refused("101_A", "no_item")})
    out = run(Search(["101_A"]), stat, CITY_Q, check_retable="shadow")
    assert "would_retable" not in answer_trace(out)[-1]["thought"]


def test_retable_off_is_the_current_flow():
    stat = Stat({"101_A": _check_refused("101_A", "no_item"), "101_B": city_count("101_B")})
    out = run(Search(["101_A", "101_B"]), stat, CITY_Q)
    assert [k for _, k in stat.calls] == ["101_A"] and "would_retable" not in answer_trace(out)[-1]["thought"]


def test_retable_rejects_an_unknown_mode():
    with pytest.raises(ValueError):
        run(Search(["101_A"]), Stat({}), CITY_Q, check_retable="yes")


def test_a_carried_over_turn_refused_by_the_check_still_searches_again():
    search = Search(["101_A"])
    stat = Stat({"101_A": city_count("101_A")})
    ask = conversation(search, stat, check_retable="on")
    ask(CITY_Q)
    stat.by_key["101_A"] = _check_refused("101_A", "no_item")
    chat_result(ask("2020년은?"))
    assert len(search.questions) == 2


def test_a_recorded_calculation_replan_keeps_the_old_alternate_table_retry():
    """refused:calculation은 T3-112 거절을 기록만 한 값이라 검사 거절로 치지 않는다(ALT_TABLE_BUDGET 재시도 그대로)."""
    stat = Stat({"101_A": _check_refused("101_A", "no_item", final="refused:calculation"),
                 "101_B": city_count("101_B")})
    run(Search(["101_A", "101_B"]), stat, CITY_Q, alt_table_budget=1)
    assert [k for _, k in stat.calls] == ["101_A", "101_B"]


def test_retable_on_does_not_ask_the_first_table_alone_after_a_together_refusal():
    from tests.test_together import Many, together_search

    stat = Stat({})  # 표 하나로 물으면 KeyError
    many = Many({("101_A", "101_B"): _check_refused("101_A", "no_item")})
    out = build(together_search(["101_A", "101_B"], ["101_A", "101_B"]), stat, many)
    assert len(many.calls) == 1 and stat.calls == [] and chat_result(out).outcome == "refused"


def build(search, stat, many):
    from kosis_agent.graph.main_graph import build_graph
    from tests.test_workflow import STAT_LLM

    return build_graph(search, STAT_LLM, summarize=stat, summarize_many=many, check_retable="on").invoke(
        {"messages": [("user", "2023년 서울 혼인 100건당 이혼 건수")]})
