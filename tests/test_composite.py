"""T3-100 composite tables: split rules keep shared conditions, per-indicator tables go to phase 1's multi-table path
once, and review says when an answer misses asked years or tables."""

from datetime import date

from kosis_agent.graph.coverage import check, required_years
from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.multiquery import YEAR_LIST_COMMA, _share, _weak_parts
from kosis_agent.graph.step_tools import MISSING_TABLES_TEXT, review
from kosis_agent.retrieval.search import operand_keys
from kosis_ai.schemas import Fact, FactPart, StatAnswer, StatResult
from kosis_chat.schemas.io import StatOutput
from kosis_rag.parse.node import parse_query
from kosis_rag.schemas.io import SearchOutput

from tests.test_multiquery import KeyedSearch
from tests.test_workflow import STAT_LLM, Stat, answered, refused, source, table

TODAY = date(2026, 12, 2)


# ---------------------------------------------------------------- split rules
def test_particles_follow_the_final_consonant_rule():
    # "나이랑" = "나이" + "랑" (no final consonant before 랑), not "나" + "이랑"
    assert _weak_parts("처음 결혼하는 나이랑 처음 출산하는 나이") == ["처음 결혼하는 나이", "처음 출산하는 나이"]
    assert _weak_parts("서울이랑 부산") == ["서울", "부산"]
    assert _weak_parts("출생아 수와 사망자 수") == ["출생아 수", "사망자 수"]
    assert _weak_parts("결혼 비율과 이혼 비율") == ["결혼 비율", "이혼 비율"]  # ㄹ final consonant takes 과
    assert _weak_parts("혼인 건수과 이혼") == ["혼인 건수과 이혼"]  # 과 after a vowel is not a particle
    assert _weak_parts("출생아 수 및 사망자 수") == ["출생아 수", "사망자 수"]


def test_a_year_list_comma_is_not_a_cut():
    held = YEAR_LIST_COMMA.sub(lambda m: m.group(1) + "|", "2025년, 2035년, 2045년에 각각")
    assert held == "2025년|2035년|2045년에 각각"


def test_shared_conditions_come_from_anywhere_in_the_question():
    question = "작년 서울 여자 기준 처음 결혼하는 나이랑 처음 출산하는 나이가 보통 몇 살 차이정도 나"
    assert _share("처음 출산하는 나이가 보통 몇 살 차이정도 나", question, parse_query).startswith("작년 서울 여자 ")
    trailing = "대구광역시의 1인 가구 수, 65세 이상 고령인구 수는 2025년, 2035년, 2045년에 각각 어떻게 전망되나요?"
    shared = _share("65세 이상 고령인구 수", trailing, parse_query)
    assert shared.startswith("2025년, 2035년, 2045년 대구광역시") and "전망" in shared
    two = "2015년과 2025년 서울 남편의 평균 이혼 연령은 평균 초혼 연령보다 몇 살 높았어"
    assert _share("평균 초혼 연령", two, parse_query).startswith("2015년 2025년 서울")
    own = "2024년 서울 출생아 수"
    assert _share(own, "2024년 서울 출생아 수, 2020년 부산 사망자 수는?", parse_query) == own  # nothing missing


# ---------------------------------------------------------------- per-indicator tables
def test_operand_keys_pick_one_table_per_indicator_inside_the_search_result():
    out = SearchOutput(question="q", route="found", picked=[table("101_A")],
                       candidates=[table("101_A"), table("101_B"), table("101_C")])
    assert operand_keys(out, [["101_X", "101_B"], ["101_A"]]) == ["101_B", "101_A"]
    assert operand_keys(out, [["101_A"], ["101_Z"]]) == []  # one indicator has no table in the result
    assert operand_keys(out, [["101_A", "101_B"]]) == []  # one indicator is not a composite question
    refused_out = SearchOutput(question="q", route="refuse", refusal_reason="no_item")
    assert operand_keys(refused_out, [["101_A"], ["101_B"]]) == []


class Many:
    """Phase 1 multi-table stand-in (summarize_stats_run): records (question, keys)."""

    def __init__(self, out: StatOutput):
        self.out, self.calls = out, []

    def __call__(self, question, keys, *, llm=None, retry_interval=0.0, **_):
        self.calls.append((question, list(keys)))
        return self.out


def multi_answer(keys: list[str]) -> StatOutput:
    one = answered(keys[0]).answer
    return StatOutput(answer=one.model_copy(update={"sources": [source(k) for k in keys]}))


QUESTION = "2024년 경기도 출생아 수와 외국인주민 수 알려줘"
SEARCH = {"외국인": "110_TX_FOREIGN", "출생": "101_DT_BIRTH"}


def test_a_split_turn_asks_the_multi_table_path_once_with_the_whole_question():
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    many = Many(multi_answer(["101_DT_BIRTH", "110_TX_FOREIGN"]))
    out = build_graph(KeyedSearch(SEARCH), STAT_LLM, summarize=stat, summarize_many=many, composite=True).invoke(
        {"messages": [("user", QUESTION)]})
    assert many.calls == [(QUESTION, ["101_DT_BIRTH", "110_TX_FOREIGN"])] and stat.calls == []
    assert out["outcome"] == "answered" and out["sub_results"] is None and out["table_key"] == "101_DT_BIRTH"
    assert out["review"]["coverage"] is True


def test_a_refused_multi_table_answer_falls_back_to_one_answer_per_part():
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    many = Many(refused("101_DT_BIRTH", "no_item"))
    out = build_graph(KeyedSearch(SEARCH), STAT_LLM, summarize=stat, summarize_many=many, composite=True).invoke(
        {"messages": [("user", QUESTION)]})
    assert len(many.calls) == 1 and sorted(k for _, k in stat.calls) == ["101_DT_BIRTH", "110_TX_FOREIGN"]  # T3-118: at once
    assert [r["outcome"] for r in out["sub_results"]] == ["answered", "answered"]
    assert [r["table_key"] for r in out["sub_results"]] == ["101_DT_BIRTH", "110_TX_FOREIGN"]


def test_composite_off_keeps_the_old_multi_path():
    stat = Stat({"110_TX_FOREIGN": answered("110_TX_FOREIGN"), "101_DT_BIRTH": answered("101_DT_BIRTH")})
    many = Many(multi_answer(["101_DT_BIRTH", "110_TX_FOREIGN"]))
    build_graph(KeyedSearch(SEARCH), STAT_LLM, summarize=stat, summarize_many=many).invoke(
        {"messages": [("user", QUESTION)]})
    assert many.calls == [] and len(stat.calls) == 2


# ---------------------------------------------------------------- coverage
def answer_with_periods(periods: list[str | None], key: str = "101_A") -> StatAnswer:
    facts = [Fact(id=f"f{i}", value=1.0, source_ref=f"{key}|T1|{p}", period=p, unit="명")
             for i, p in enumerate(periods)]
    return StatAnswer(outcome="answered", text="답", result=StatResult(facts=facts),
                      parts=[FactPart(fact_id=f.id) for f in facts], source=source(key))


def test_required_years_expand_ranges_only_for_trends():
    assert required_years("2023년부터 2025년까지 부산의 연도별 혼인 1건당 출생아 수는 어떻게 변했어?", TODAY) == {2023, 2024, 2025}
    assert required_years("2010년부터 2020년까지 얼마나 늘었어?", TODAY) == {2010, 2020}
    assert required_years("2015~2020년 서울 인구 추이", TODAY) == set(range(2015, 2021))
    assert required_years("1990~1995년생 여성 중 2025년 육아휴직 비율", TODAY) == {2025}  # birth years are not periods
    assert required_years("2005년이랑 작년을 비교해서 경기도 외국인", TODAY) == {2005, 2025}


def test_coverage_reports_missing_years_and_tables():
    question = "2023년부터 2025년까지 부산의 연도별 혼인 1건당 출생아 수는 어떻게 변했어?"
    assert check(question, answer_with_periods(["2023", "2025"]), ["101_A"], TODAY) == \
        {"missing_years": ["2024"], "missing_tables": 0}
    assert check(question, answer_with_periods(["2023", "2024", "2025"]), ["101_A", "101_B"], TODAY) == \
        {"missing_years": [], "missing_tables": 1}  # two tables asked, the answer read one
    assert check(question, answer_with_periods([None]), ["101_A"], TODAY)["missing_years"] == []  # no periods: unknown


def test_review_says_what_the_answer_left_out():
    src = source("101_A").model_dump(mode="json")
    got = review("답 조사 표 A", src, True, False, False, numbers_origin="code", missing_years=["2024"], missing_tables=1)
    assert not got["ok"] and got["review"]["coverage"] is False
    assert "질문의 2024년 값은 이 답에 없어요" in got["text"] and MISSING_TABLES_TEXT in got["text"]
