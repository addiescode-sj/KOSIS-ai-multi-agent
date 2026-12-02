"""T3-72 검색용 · 계산용 문장: 보존 검사(queries.broken)와 한 번 생성(queries.rewrite_queries).

오프라인 테스트다. Qwen 판단은 정해 둔 QueriesStep을 돌려주는 가짜를 쓴다. 문장은 모두 이 테스트를 위해 새로 쓴 것이다
(평가 골든 문장 아님). 확인하는 것:
- 낱말은 바꿔도 되고, 숫자 · 연도 · 지역 · 조건 말은 지켜야 한다
- 새 연도는 오늘 기준 상대 시점 말 · 두 자리 연도로 설명될 때만 허용된다. 비교 기준("작년 대비")은 바꾸면 안 된다
- 두 문장은 따로 검사한다. 한쪽이 걸려도 다른 쪽은 쓴다
- 멀티턴: 직전 질문의 연도 · 숫자 · 지역은 가져와도 된다. 복합 질문: 지표 둘을 한 문장에 둔다
"""

from datetime import date

from kosis_agent.graph.queries import broken, relative_years, rewrite_queries
from kosis_agent.graph.react import QueriesStep, parse_step
from kosis_rag.parse.node import parse_query

TODAY = date(2026, 11, 29)


def check(text, source, kind="search", previous=None):
    return broken(text, source, parse=parse_query, today=TODAY, kind=kind, previous=previous)


class FakeJudge:
    def __init__(self, step):
        self.step, self.seen = step, []

    def rewrite_queries(self, question, today, previous=None):
        self.seen.append((question, today, previous))
        if isinstance(self.step, Exception):
            raise self.step
        return self.step


def test_words_may_change_when_conditions_stay():
    assert check("2020년 서울 출생아 수", "2020년에 서울에서 태어난 아기가 몇 명이야?") is None


def test_a_relative_year_becomes_the_year_counted_from_today():
    assert relative_years("작년 서울 인구", TODAY) == {2025}
    assert relative_years("재작년이랑 올해", TODAY) == {2024, 2026}
    assert relative_years("3년 전 부산 인구", TODAY) == {2023}
    assert check("2025년 서울 출생아 수", "작년 서울 출생아 수") is None
    assert check("2023년 부산 인구", "3년 전 부산 인구") is None  # 'N년 전'의 N은 사라져도 된다


def test_a_year_not_explained_by_the_question_is_dropped():
    assert check("2024년 서울 출생아 수", "서울 출생아 수") == "year"
    assert check("2024년 서울 출생아 수", "작년 서울 출생아 수") == "year"  # 작년 = 2025
    assert check("서울 출생아 수", "2020년 서울 출생아 수") == "year"  # 명시 연도가 빠짐


def test_a_relative_word_used_as_a_comparison_base_is_not_converted():
    assert relative_years("2020년 서울 출생아 수 전년 대비 증감", TODAY) == set()
    assert check("2020년 서울 출생아 수 2025년 대비 증감", "2020년 서울 출생아 수 작년 대비 증감") == "year"


def test_the_year_before_last_is_not_read_as_last_year_compared():
    """T3-79: '재작년과 비교'를 '작년과 비교'(비교 기준)로 읽지 않는다. 재작년은 오늘 기준 연도다."""
    assert relative_years("재작년과 비교한 서울 인구", TODAY) == {2024}
    assert relative_years("재작년보다 늘어난 서울 인구", TODAY) == {2024}
    assert check("2024년과 비교한 서울 인구", "재작년과 비교한 서울 인구") is None
    assert relative_years("작년과 비교한 서울 인구", TODAY) == set()  # 비교 기준은 그대로


def test_a_two_digit_year_may_become_four_digits_but_a_duration_may_not():
    assert relative_years("95년 대구 인구", TODAY) == {1995}
    assert relative_years("05년 대구 인구", TODAY) == {2005}
    assert check("1995년 대구 인구", "95년 대구 인구") is None
    assert relative_years("20년 이상 거주한 가구", TODAY) == set()
    assert check("2020년 이상 거주한 가구", "20년 이상 거주한 가구") == "year"


def test_numbers_are_kept_and_not_invented():
    assert check("2020년 서울 인구", "2020년 서울 65세 이상 인구") == "number"
    assert check("2020년 서울 30대 인구", "2020년 서울 인구") == "number"


def test_the_region_set_is_kept():
    assert check("2020년 출생아 수", "2020년 서울 출생아 수") == "region"
    assert check("2020년 서울 부산 출생아 수", "2020년 서울 출생아 수") == "region"


def test_condition_words_are_kept_in_the_calc_query_only():
    source = "2020년 서울을 제외한 여자 65세 이상 인구"
    assert check("2020년 서울 여자 65세 이상 인구", source, kind="calc") == "condition"  # 제외가 빠짐
    assert check("2020년 서울을 제외한 65세 이상 인구", source, kind="calc") == "condition"  # 여자가 빠짐
    assert check("2020년 서울을 제외한 여자 65세 인구", source, kind="calc") == "condition"  # 이상이 빠짐
    assert check("2020년 서울 제외 여성 65세 이상 인구", source, kind="calc") is None
    assert check("2020년 서울 여자 65세 인구", source, kind="search") is None  # 검색용은 조건 말을 보지 않는다


def test_an_empty_multi_line_or_bloated_sentence_is_dropped():
    assert check("  ", "서울 인구") == "form"
    assert check("서울 인구\n부산 인구", "서울 인구") == "form"
    assert check("서울 인구 " * 10, "서울 인구") == "form"


def test_a_follow_up_may_take_year_number_and_region_from_the_previous_question():
    previous = "2020년 서울 65세 이상 인구"
    assert check("2020년 부산 65세 이상 인구", "부산은?", previous=previous) is None
    assert check("2020년 부산 65세 이상 인구", "부산은?") == "year"  # 직전 질문 없이는 설명되지 않는다
    assert check("2020년 서울 65세 이상 인구", "부산은?", previous=previous) == "region"  # 이번 질문의 지역이 빠짐
    assert check("2021년 부산 65세 이상 인구", "부산은?", previous=previous) == "year"


def test_a_compound_question_keeps_both_measures_in_one_sentence():
    source = "2022년 서울 혼인 건수가 이혼 건수의 몇 배야?"
    assert check("2022년 서울 혼인 건수 이혼 건수", source) is None
    assert check("2022년 서울 혼인 건수는 이혼 건수의 몇 배인가요?", source, kind="calc") is None


def test_the_two_sentences_are_checked_separately():
    judge = FakeJudge(QueriesStep(thought="작년=2025", search_query="2025년 서울 출생아 수",
                                  calc_query="2024년 서울 출생아 수는 몇 명인가요?"))
    out = rewrite_queries("작년 서울에서 태어난 아기 수", judge=judge, parse=parse_query, today=TODAY)
    assert out["search_query"] == "2025년 서울 출생아 수" and out["search_dropped"] is None
    assert out["calc_query"] is None and out["calc_dropped"] == "year"
    assert out["by"] == "llm" and judge.seen == [("작년 서울에서 태어난 아기 수", TODAY, None)]


def test_null_or_the_same_sentence_keeps_the_original():
    judge = FakeJudge(QueriesStep(thought="그대로", search_query=None, calc_query="2015년 경기도 여자 미혼 인구"))
    out = rewrite_queries("2015년 경기도 여자 미혼 인구", judge=judge, parse=parse_query, today=TODAY)
    assert out["search_query"] is None and out["calc_query"] is None
    assert out["search_dropped"] is None and out["calc_dropped"] is None


def test_no_judge_or_a_judge_failure_keeps_the_original():
    for judge in (None, FakeJudge(RuntimeError("server down"))):
        out = rewrite_queries("서울 인구", judge=judge, parse=parse_query, today=TODAY)
        assert out["search_query"] is None and out["calc_query"] is None and out["by"] == "none"


def test_the_previous_question_reaches_the_judge():
    judge = FakeJudge(QueriesStep(thought="이어 묻는 말", search_query="2020년 부산 65세 이상 인구", calc_query=None))
    out = rewrite_queries("부산은?", judge=judge, parse=parse_query, today=TODAY, previous="2020년 서울 65세 이상 인구")
    assert out["search_query"] == "2020년 부산 65세 이상 인구" and judge.seen[0][2] == "2020년 서울 65세 이상 인구"


def test_a_blank_or_null_string_from_the_model_is_read_as_null():
    step = parse_step('{"thought": "그대로", "search_query": "null", "calc_query": ""}', QueriesStep)
    assert step.search_query is None and step.calc_query is None
