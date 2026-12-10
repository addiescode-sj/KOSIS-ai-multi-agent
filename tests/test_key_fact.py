"""12/3 QA 핵심 수치: 답이 인용한 숫자 가운데 질문이 묻는 값 하나를 가벼운 판단 모델이 고른다(pick_key_fact).

오프라인 테스트다. 판단 모델은 정해 둔 KeyFactStep을 돌려주는 가짜를 쓴다. 답은 실전 1 StatAnswer JSON 모양으로 새로 쓴 것이다
(평가 골든 아님). 확인하는 것:
- 카드는 답 문장이 인용한 순서이고, 각 숫자 앞의 문장 조각이 그 숫자가 무엇인지 말한다
- 숫자가 하나면 모델을 부르지 않는다. 모델이 없거나 실패하거나 번호가 목록 밖이면 None(화면은 첫 숫자)
- 그래프 review 뒤에 key_fact_id가 결과로 나간다
"""

from kosis_agent.graph.react import KeyFactStep
from kosis_agent.graph.step_tools import key_fact, key_fact_cards


def answer(*facts, texts):
    parts = []
    for text, fact in zip(texts, facts):
        parts += [{"kind": "text", "text": text}, {"kind": "fact", "fact_id": fact["id"]}]
    return {"outcome": "answered", "parts": parts + [{"kind": "text", "text": "입니다."}], "result": {"facts": list(facts)}}


SHARE = answer({"id": "f1", "value": 46.0, "unit": "건"}, {"id": "f2", "value": 394.0, "unit": "건"},
               {"id": "f3", "value": 11.68, "unit": "%", "derivation": "f1 / f2 * 100"},
               texts=["2025년 경기도 75세 이상 남편 ", ", 2025년 경기도 남편 ", ", 75세 이상의 비중 "])


class FakeJudge:
    def __init__(self, reply):
        self.reply, self.seen = reply, []

    def key_fact(self, question, cards):
        self.seen.append((question, cards))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_cards_name_each_cited_number_by_the_words_before_it():
    assert key_fact_cards(SHARE) == [("f1", "2025년 경기도 75세 이상 남편 46건"), ("f2", "2025년 경기도 남편 394건"),
                                     ("f3", "75세 이상의 비중 11.68% (계산)")]


def test_the_judge_picks_one_of_the_cited_numbers():
    judge = FakeJudge(KeyFactStep(thought="비중을 물음", fact=3))
    got = key_fact("75세 이상의 비율은?", SHARE, judge=judge)
    assert got["fact_id"] == "f3" and got["by"] == "llm" and len(judge.seen[0][1]) == 3


def test_one_number_needs_no_judge_and_a_bad_pick_falls_back_to_the_first():
    one = answer({"id": "f1", "value": 14010.0, "unit": "명"}, texts=["2025년 부산 출생아 수는 "])
    judge = FakeJudge(KeyFactStep(thought="", fact=1))
    assert key_fact("출생아 수", one, judge=judge)["fact_id"] == "f1" and not judge.seen
    for bad in (FakeJudge(KeyFactStep(thought="", fact=9)), FakeJudge(RuntimeError("down")), None):
        assert key_fact("75세 이상의 비율은?", SHARE, judge=bad)["fact_id"] is None


def test_a_comparison_offers_each_side_by_name_and_zero_means_none():
    """T3-132: "각각 A건, B건"의 B도 이름이 보인다. 0(고를 수 없음)이면 None."""
    pair = answer({"id": "f1", "value": 42471.0, "unit": "건", "dims": {"시도별": "서울특별시"}},
                  {"id": "f2", "value": 62629.0, "unit": "건", "dims": {"시도별": "경기도"}},
                  {"id": "f3", "value": 20158.0, "unit": "건", "derivation": "f2 - f1"},
                  texts=["두 지역의 혼인 건수는 각각 ", ", ", "으로, 그 차이는 "])
    assert [c for _, c in key_fact_cards(pair)][1] == "경기도 62,629건"
    got = key_fact("비교해줘", pair, judge=FakeJudge(KeyFactStep(kind="비교", thought="차이", fact=3)))
    assert got == {"fact_id": "f3", "by": "llm", "thought": "비교: 차이"}
    assert key_fact("비교해줘", pair, judge=FakeJudge(KeyFactStep(kind="나열", fact=0)))["fact_id"] is None


def test_a_symbol_cell_is_not_offered():
    blank = answer({"id": "f1", "value": None, "unit": "명", "raw": "-"}, {"id": "f2", "value": 3.0, "unit": "명"},
                   texts=["서울 ", ", 부산 "])
    assert [fid for fid, _ in key_fact_cards(blank)] == ["f2"]


def test_the_graph_returns_the_picked_fact_after_review_and_only_with_a_judge():
    from kosis_agent.graph.main_graph import build_graph
    from kosis_agent.graph.state import chat_result
    from tests.test_workflow import STAT_LLM, Search, Stat, answered

    def run(**kw):
        graph = build_graph(Search(["101_A"]), STAT_LLM, summarize=Stat({"101_A": answered("101_A")}), **kw)
        return graph.invoke({"messages": [("user", "2024년 서울 출생아 수")]})

    judge = FakeJudge(KeyFactStep(thought="", fact=1))
    out = run(key_judge=judge)
    assert out["key_fact_id"] == "f1" and chat_result(out).key_fact_id == "f1" and not judge.seen  # 숫자 하나: 규칙
    assert [s["by"] for s in out["trace"] if s["step"] == "key_fact"] == ["rule"]
    out = run()
    assert out.get("key_fact_id") is None and all(s["step"] != "key_fact" for s in out["trace"])