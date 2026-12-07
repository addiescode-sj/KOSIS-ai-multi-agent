"""T3-114: 상대 연도 기준 통일 + 지역 오타는 되묻기.

테스트 문장은 답(코드)을 보지 않은 별도 에이전트가 지은 것이다(12/7). 확인하는 것:
- 검색 재작성 검사(queries)가 앞 시점 기준 말("전년", "그 이듬해", "2년 뒤")을 직전 연도에서 센 연도로 받아들이고,
  비교 기준 말("작년 대비")은 연도로 보지 않는다. "그 N년 전"은 오늘 기준이 아니다.
- 27B가 짚은 지역 오타는 코드가 확인한 것만 되묻는다(질문에 그대로 있음 · 파서가 지역으로 못 읽음 · 짐작한 이름은 지역).
- 되묻기 답 "네" · 지역 이름이면 원 질문을 고쳐 찾고, 그 밖의 답은 지금처럼 원 질문과 합친다.
- 프롬프트에서 "오타는 고친다"가 빠졌다.
"""

from datetime import date

import pytest

from kosis_agent.graph.context import absolute_year
from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.queries import broken, relative_years
from kosis_agent.graph.react import Judge, UnderstandStep, parse_step
from kosis_agent.graph.state import new_checkpointer
from kosis_agent.graph.step_tools import classify, region_clarify_text, region_reply, typo_region
from kosis_rag.parse.node import parse_query
from tests.test_workflow import STAT_LLM, Search, Stat, answered

TODAY = date(2026, 12, 7)


# ---------------------------------------------------------------- 상대 연도 (queries 검사)
@pytest.mark.parametrize("previous, question, text", [
    ("2020년 경기도 출생아 수 알려줘", "전년은 어땠어?", "2019년 경기도 출생아 수"),
    ("2018년 광주광역시 혼인 건수 보여줘", "그 이듬해는?", "2019년 광주광역시 혼인 건수"),
    ("2019년 세종특별자치시 이혼 건수 알려줘", "2년 뒤는 어때?", "2021년 세종특별자치시 이혼 건수"),
])
def test_a_year_counted_from_the_previous_question_is_allowed(previous, question, text):
    assert broken(text, question, parse=parse_query, today=TODAY, previous=previous) is None


def test_a_comparison_word_is_not_turned_into_a_year():
    previous = "2022년 울산광역시 고용률이 얼마야?"
    assert broken("2025년 울산광역시 고용률", "작년 대비 얼마나 늘었어?", parse=parse_query, today=TODAY,
                  previous=previous) == "year"
    assert relative_years("작년에 비해 늘었어?", TODAY) == set() and relative_years("작년과 비교하면?", TODAY) == set()


def test_last_year_is_from_today_and_the_n_years_before_that_is_not():
    assert relative_years("작년 서울 출생아 수", TODAY) == {2025}
    assert relative_years("3년 전 서울 출생아 수", TODAY) == {2023}
    assert relative_years("그 3년 전은?", TODAY) == set()  # 직전 질문 연도 기준(_anchored)
    assert relative_years("전년도는?", TODAY) == set()  # 전년도는 더 이상 오늘 기준이 아니다


# ---------------------------------------------------------------- 지역 오타 확인 (코드)
TYPOS = [  # (질문, 오타 낱말, 짐작한 이름)
    ("2021년 대귀 출생아 수 알려줘", "대귀", "대구광역시"),
    ("2019년 인천광억시 혼인 건수는 몇 건이야?", "인천광억시", "인천광역시"),
    ("2022년 충남 말고 충청부도 고용률 보여줘", "충청부도", "충청북도"),
    ("2020년 제쥬도 사망자 수 알려줘", "제쥬도", "제주특별자치도"),
    ("2023년 강언도 실업률이 얼마야?", "강언도", "강원특별자치도"),
    ("2018년 서을특별시 이혼 건수 알려줘", "서을특별시", "서울특별시"),
]


def typo(word, guess, action="clarify"):
    return UnderstandStep(thought="지역 오타", action=action, missing=["지역"], unclear_region=word, region_guess=guess)


@pytest.mark.parametrize("question, word, guess", TYPOS)
def test_a_typo_the_parser_cannot_read_is_asked_back(question, word, guess):
    assert typo_region(typo(word, guess), question, parse_query) == {"unclear": word, "guess": guess}


@pytest.mark.parametrize("question, word", [
    ("2021년 대전 출생아 수 알려줘", "대전"), ("2022년 경북 고용률은 어떻게 돼?", "경북"),
    ("2020년 부산광역시 혼인 건수 보여줘", "부산광역시"), ("2023년 전남 사망자 수가 궁금해", "전남"),
])
def test_a_real_region_is_never_treated_as_a_typo(question, word):
    assert typo_region(typo(word, "대구광역시"), question, parse_query) is None


def test_a_typo_claim_that_code_cannot_confirm_is_dropped():
    question = "2021년 대귀 출생아 수 알려줘"
    assert typo_region(typo("대귀", "출생아"), question, parse_query) is None  # 짐작이 지역이 아님
    assert typo_region(typo("대귀", None), question, parse_query) is None  # 짐작 없음
    assert typo_region(typo("대기", "대구광역시"), question, parse_query) is None  # 질문에 없는 말
    assert typo_region(typo("대귀", "대구광역시", action="search"), question, parse_query) is None
    # 리뷰 지적: 바른 지역 이름의 한 조각을 짚은 경우
    assert typo_region(typo("주", "광주광역시"), "2020년 광주 혼인 건수", parse_query) is None


def test_without_stat_today_a_word_from_today_is_left_for_phase1():
    # 12/7 리뷰: STAT_TODAY가 없으면 실전 1이 "작년"을 표의 최신 시점으로 읽는다. 이어 묻기에서도 바꾸지 않는다
    prev = parse_query("2020년 경기도 출생아 수 알려줘")
    assert absolute_year("작년은?", prev, None) is None
    assert absolute_year("전년은?", prev, None) == "2019년은?"  # 직전 연도 기준 말은 그대로 계산


@pytest.mark.parametrize("question", ["2070년 전망 알려줘", "2010년 후반 출생아 수", "전해 주세요", "그 2년 전체는?"])
def test_a_year_or_an_ordinary_word_is_not_read_as_a_relative_year(question):
    # 리뷰 지적: 네 자리 연도의 끝자리("2070년 전"의 70년 전) · "후반" · "전해 주세요"를 상대 연도로 읽지 않는다
    assert absolute_year(question, parse_query("2020년 경기도 출생아 수 알려줘"), TODAY) is None


class FakeJudge:
    def __init__(self, *answers):
        self.answers, self.questions = list(answers), []

    def understand(self, question, previous):
        self.questions.append(question)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def run(question, judge, pending=None, region=None):
    return classify(question, None, None, pending, judge=judge, parse=parse_query, interpreter="llm", llm=None,
                    regions_of=None, pending_region=region)


def test_a_confirmed_typo_clarifies_even_though_the_question_has_a_measure():
    out = run("2021년 대귀 출생아 수 알려줘", FakeJudge(typo("대귀", "대구광역시")))
    assert out["intent"] == "clarify" and out["missing"] == ["지역"]
    assert out["region_clarify"] == {"unclear": "대귀", "guess": "대구광역시", "question": "2021년 대귀 출생아 수 알려줘"}


def test_an_unconfirmed_typo_goes_back_to_search():
    out = run("2021년 대전 출생아 수 알려줘", FakeJudge(typo("대전", "대구광역시")))
    assert out["intent"] == "search" and not out.get("region_clarify")  # 지표가 있는 clarify → 검색(지금 보정)


# ---------------------------------------------------------------- 되묻기 답
PENDING = "2020년 제쥬도 사망자 수 알려줘"
REGION = {"unclear": "제쥬도", "guess": "제주특별자치도"}


@pytest.mark.parametrize("reply, fixed", [
    ("네", "2020년 제주특별자치도 사망자 수 알려줘"),
    ("맞아요", "2020년 제주특별자치도 사망자 수 알려줘"),
    ("아니요, 울산이요", "2020년 울산광역시 사망자 수 알려줘"),
    ("그거 말고 2021년 혼인 건수", None),  # 지역 답이 아님 → 지금의 합치기
    ("아니", None),
])
def test_the_reply_fixes_the_original_question(reply, fixed):
    assert region_reply(PENDING, reply, REGION, parse_query) == fixed


def test_a_yes_reply_searches_with_the_fixed_question():
    judge = FakeJudge(UnderstandStep(thought="검색", action="search"))
    out = run("네", judge, pending=PENDING, region=REGION)
    assert judge.questions == ["2020년 제주특별자치도 사망자 수 알려줘"]
    assert out["intent"] == "search" and out["rewritten"] and out["relation"] == "new"
    assert out["resolved_question"] == "2020년 제주특별자치도 사망자 수 알려줘"
    assert out["trace"][0]["action"] == "region_fixed"


def test_another_reply_is_merged_like_before():
    out = run("아니", FakeJudge(UnderstandStep(thought="검색", action="search")), pending=PENDING, region=REGION)
    assert out["intent"] == "rewrite" and out["rewrite_source"].startswith("원래 질문: " + PENDING)


def test_the_whole_graph_asks_back_then_answers_with_the_fixed_region():
    judge = FakeJudge(typo("서을특별시", "서울특별시"), UnderstandStep(thought="검색", action="search"))
    search, stat = Search(["101_A"]), Stat({"101_A": answered("101_A")})
    g = build_graph(search, STAT_LLM, summarize=stat, judge=judge, steps="b", checkpointer=new_checkpointer())
    cfg = {"configurable": {"thread_id": "t"}}
    first = g.invoke({"messages": [("user", "2018년 서을특별시 이혼 건수 알려줘")]}, cfg)
    assert first["outcome"] == "clarify" and search.questions == []
    assert first["messages"][-1].content == region_clarify_text("서을특별시", "서울특별시")
    assert first["pending_clarify"] == "2018년 서을특별시 이혼 건수 알려줘"
    second = g.invoke({"messages": [("user", "네")]}, cfg)
    assert search.questions == ["2018년 서울특별시 이혼 건수 알려줘"] and second["outcome"] == "answered"
    assert second["pending_clarify"] is None and second["region_clarify"] is None
    assert second["topic_questions"][-1] == "2018년 서울특별시 이혼 건수 알려줘"  # "네"가 아니라 고친 질문


# ---------------------------------------------------------------- 프롬프트
class Recorder:
    def __init__(self, reply):
        self.reply, self.messages = reply, []

    def invoke(self, messages):
        self.messages.append(messages)
        return type("Reply", (), {"content": self.reply})()


def test_prompts_no_longer_tell_the_model_to_fix_typos():
    model = Recorder('{"thought": "t", "search_query": null}')
    Judge(model).rewrite_queries("2021년 대귀 출생아 수", TODAY)
    system = model.messages[0][0][1]
    assert "오타는 고친다" not in system and "고쳐 쓰지 않는다" in system
    assert "전년 · 전년도" in system and "작년에 비해" in system


def test_understand_reads_the_typo_fields_leniently():
    got = parse_step('{"thought": "t", "action": "clarify", "missing": ["지역"], "unclear_region": "대귀", '
                     '"region_guess": "null"}', UnderstandStep)
    assert (got.unclear_region, got.region_guess) == ("대귀", None)
    model = Recorder('{"thought": "t", "action": "search", "missing": []}')
    Judge(model).understand("2021년 대귀 출생아 수", None)
    assert "unclear_region" in model.messages[0][0][1] and "지역 오타" in model.messages[0][0][1]
