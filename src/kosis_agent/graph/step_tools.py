"""파이프라인 판단 단계를 LangChain 툴로 감싼다 (T3-70).

T3-03까지는 이 단계들이 "툴로 만들면 agent 채점이 extra_call로 감점한다"는 이유로 노드 안에 숨어 있었다. 이제 모두
`execute_tool <name>` span(인자·결과)으로 남는다. 채점은 이 툴들을 "선택" 툴로 본다(evals/evaluators/agent/tools.py):
불러도 감점하지 않고, 결과를 만드는 툴(summarize_stat·make_chart·combine_values)을 필요 없이 부른 경우만 extra_call이다.

- classify_question  질문 분류: understand 판단(Qwen) · 후속 질문 규칙·이월 해석(read_turn, LLM 단계 포함) · 분해(split_question,
                     LLM 단계 포함) · 분해 검토(Judge.split). 결과는 이번 턴 상태에 그대로 넣을 필드들이다.
- rewrite_question   검색 문장 재작성(Judge.rewrite, grounded) + 충분성 판단(Judge.sufficiency).
- review_answer      코드 검수: 출처 줄(코드 citation)을 붙이고 숫자 검증·차트 여부를 기록한다. LLM 없음.

후보 검색(retrieve_candidates)은 retrieval/search.py에 있다. 툴은 숫자를 만들지 않는다. 노드는 툴 결과를 상태로 옮기기만
하므로 분기 로직은 T3-69와 같다.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain_core.tools import BaseTool, tool

from kosis_agent.graph.context import (NEW_QUESTION_CHARS, LLMReader, Mode, chart_request, leftover, read_turn,
                                       refers_to_previous_table)
from kosis_agent.graph.followup import RegionsOf, follow_up, region_gap
from kosis_agent.graph.multiquery import SplitReader, split_question
from kosis_agent.graph.react import Judge, Steps, UnderstandStep, grounded, safe
from kosis_ai.schemas import Source
from kosis_rag.parse.schemas import ParsedQuery

STEP_TOOL_NAMES = ("classify_question", "rewrite_question", "retrieve_candidates", "review_answer", "rewrite_queries")

# T3-103: 실전 1이 코드 검증을 거치지 않은 숫자로 답했을 때 붙이는 안내 (코드 고정 문장, 숫자 없음)
UNVERIFIED_TEXT = "※ 이 답의 숫자는 코드 검증을 거치지 않았어요. 출처 통계표의 원자료로 확인해 주세요."


def new_question_after_clarify(pending: str, reply: str, parse: Callable[[str], ParsedQuery]) -> bool:
    """되묻기 다음 턴의 말이 원 질문과 합칠 답이 아니라 새 질문인가 (T3-103).

    원 질문에 지표·지역·기간·분류가 하나도 없고(합쳐도 잃을 조건이 없음), 이번 말이 지표 + (지역 또는 기간)을
    갖춘 문장일 때만 True. 원 질문에 조건이 있으면("청년 통계 좀") 답("고용률, 서울, 2023년")과 합쳐야 하므로 False."""
    before, now = parse(pending), parse(reply)
    if before.measures or before.regions or before.period_start or before.period_end or before.dimensions:
        return False
    return bool(now.measures and (now.regions or now.period_start or now.period_end))


def same_text(a: str, b: str) -> bool:
    """공백·끝 문장부호만 다른 같은 문장인가."""
    norm = lambda s: " ".join(s.split()).rstrip("?.!？。 ")  # noqa: E731
    return norm(a) == norm(b)


def classify(question: str, previous_question: str | None, previous_table: str | None, pending_question: str | None,
             *, judge: Judge | None, parse: Callable[[str], ParsedQuery], interpreter: Mode, llm: LLMReader | None,
             splitter: SplitReader | None, steps: Steps, regions_of: RegionsOf | None,
             previous_multi: bool = False, split_on: bool = True) -> dict:
    """이번 턴의 분류. 돌려주는 dict는 understand 노드가 이번 턴 상태(빈 상태 위)에 그대로 덮어쓰는 필드다(trace 포함).
    previous_multi = 직전 답이 표가 다른 하위 질문들이었나(T3-101). 그러면 previous_question은 원 질문 전체다.
    split_on=False(l3 계산 평가)면 질문을 나누지 않는다: 규칙 · 분해 LLM · 분해 검토를 모두 부르지 않는다."""
    note = None
    if pending_question:  # 되묻기 다음 턴: 원 질문 + 이번 답으로 다시 쓴다
        if not new_question_after_clarify(pending_question, question, parse):
            source = f"원래 질문: {pending_question}\n되묻기에 대한 답: {question}"
            return {"intent": "rewrite", "rewrite_source": source,
                    "trace": [{"step": "understand", "action": "rewrite", "by": "rule", "thought": "되묻기에 대한 답"}]}
        # T3-103: 원 질문에 잃을 조건이 없고 이번 말이 혼자 뜻이 통하는 질문이면 합치지 않고 새 질문으로 판단한다
        note = {"step": "understand", "action": "new_question", "by": "rule", "thought": "되묻기 다음 턴의 새 질문 → 합치지 않음"}
    # ReAct가 매 턴 먼저 판단한다(규칙 판단 없음). LLM이 없거나 장애면 search(= ReAct 전 동작, 범위 밖은 gate가 거절)
    got = safe(lambda: judge.understand(question, previous_question)) if judge else None
    decided, by = (got, "llm") if got is not None else (UnderstandStep(thought="판단 없음 → 검색", action="search"), "none")
    trace = [*([note] if note else []), {"step": "understand", "action": decided.action, "by": by, "thought": decided.thought}]
    if decided.action == "clarify" and (not decided.missing or parse(question).measures
                                        or len(leftover(question)) >= NEW_QUESTION_CHARS):
        # 되묻기는 무엇을 세는지 전혀 알 수 없는 짧은 말("통계 좀 보여줘", "그거 어때?")에만 남긴다. 빠진 슬롯을 말하지
        # 못했거나(T3-69), 지표 낱말이 있거나("인구", T3-95), 풀어 쓴 질문("해외로 나가서 안 돌아오는 사람이 얼마나 돼?",
        # 조건 표현을 지우고도 6자 이상)이면 검색으로 보낸다. 표가 없으면 검색 gate가 거절하고, 모호하면 실전 1이 되묻는다
        why = ("빠진 슬롯을 말하지 못한 clarify → 검색" if not decided.missing
               else "지표 낱말이 있는 clarify → 검색" if parse(question).measures else "풀어 쓴 질문의 clarify → 검색")
        decided = decided.model_copy(update={"action": "search"})
        trace.append({"step": "understand", "action": "search", "by": "rule", "thought": why})
    if decided.action == "template":
        # 거절 이유는 실전 2 gate와 같은 out_of_scope(색인 밖). 종류는 template에 둔다
        return {"intent": "template", "template": decided.kind or "not_statistics", "refusal_reason": "out_of_scope",
                "trace": trace}
    if decided.action == "clarify":
        return {"intent": "clarify", "missing": list(decided.missing), "trace": trace}
    # search·rewrite: 직전 표를 다시 쓰는 턴(지시어·이월·차트만, T3-27)인지 본다.
    # 후속 질문 규칙(T3-60)이 먼저 보고, 해당하지 않으면 기존 해석(read_turn)이 정한다
    # T3-95: llm 모드(기본)는 후속 질문 규칙 없이 27B 해석기(read_turn)가 먼저 본다
    reading = follow_up(question, previous_question, parse) if previous_table and interpreter != "llm" else None
    if reading is None:
        reading = read_turn(question, active_table=previous_table, active_question=previous_question, parse=parse,
                            mode=interpreter, llm=llm)
    if (reading.use_previous_table and not reading.chart_only
            and region_gap(reading.resolved_question, previous_table, parse, regions_of)):
        reading = reading.model_copy(update={"use_previous_table": False})  # 직전 표에 없는 시도: 새로 찾음
    again = None
    if previous_multi and not reading.chart_only and not refers_to_previous_table(question):
        # T3-101: 직전 답이 표가 다른 하위 질문들이었으면 "직전 표"(마지막 하위 질문의 표)를 바로 쓰지 않는다.
        # 해석 문장이 두 지표를 이으면 다시 나누고(multi), 하나면 그 문장으로 새로 찾는다. 지시어("그 표에서")는 직전 표를 쓴다
        reading = reading.model_copy(update={"use_previous_table": False})
        split = split_question(reading.resolved_question, parse, splitter)
        again = split if len(split.sub_questions) > 1 else None
    wants_chart = reading.chart_only or reading.chart_type is not None or chart_request(question)[0]
    # 다시 쓴 문장으로 새로 찾는 턴(지표만 바꾼 이월, 직전 표에 없는 시도): candidates가 resolved_question으로 찾는다
    search_again = not reading.use_previous_table and not reading.chart_only and reading.resolved_question != question
    # 이월 턴 = 직전 표를 쓰되 질문을 다시 쓴 턴(또는 위의 새로 찾는 턴). 지시어 턴("그 표에서 …")은 원문을 그대로 쓴다.
    carried = ((reading.use_previous_table or search_again) and not reading.chart_only
               and reading.resolved_question != question)
    base = {"resolved_question": reading.resolved_question, "interpreted_by": reading.by,
            "reused_table": reading.use_previous_table, "carried_over": carried, "chart_requested": wants_chart,
            "chart_type": reading.chart_type, "chart_only": reading.chart_only}
    if again is not None:  # 직전 multi의 지표들을 이어 묻는 턴: 하위 질문마다 다시 찾는다
        trace.append({"step": "context", "action": "multi_again", "by": reading.by,
                      "thought": f"직전 multi의 지표를 이어 다시 나눔 ({len(again.sub_questions)}개)"})
        return {**base, "intent": "search", "sub_questions": again.sub_questions, "combine_op": again.op,
                "split_by": again.by, "trace": trace}
    if reading.use_previous_table:
        action = "chart_only" if reading.chart_only else "reuse"
        trace.append({"step": "context", "action": action, "by": reading.by, "thought": "직전 표를 다시 씀"})
        return {**base, "intent": "search", "trace": trace}
    if search_again:  # 조건을 채운 독립 질문이 이미 있으므로 재작성·분해 없이 그 문장으로 찾는다
        trace.append({"step": "context", "action": "search_again", "by": reading.by,
                      "thought": "직전 조건을 채운 문장으로 새로 찾음"})
        return {**base, "intent": "search", "trace": trace}
    if decided.action == "rewrite":
        return {**base, "intent": "rewrite", "rewrite_source": f"질문: {question}", "trace": trace}
    if not split_on:
        return {**base, "intent": "search", "sub_questions": [], "combine_op": None, "split_by": None, "trace": trace}
    split = split_question(question, parse, splitter)
    subs = split.sub_questions if len(split.sub_questions) > 1 else []
    if subs and split.by == "rule" and steps == "b" and judge is not None:
        # 규칙 분해 오류는 대부분 같은 표 비교를 과분해한 것(plans/T3-46.md: rag → rewrite 14)이라 한 번 검토한다
        review = safe(lambda: judge.split(question, subs))
        if review is not None:
            trace.append({"step": "split", "action": review.action, "by": "llm", "thought": review.thought})
            if review.action == "merge":
                subs = []
    return {**base, "intent": "search", "sub_questions": subs, "combine_op": split.op if subs else None,
            "split_by": split.by if subs else None, "trace": trace}


def rewrite(source: str, feedback: str | None, *, judge: Judge | None, parse: Callable[[str], ParsedQuery],
            steps: Steps, original: str | None = None) -> dict:
    """재작성 한 번 + 충분성 판단. 판단 LLM이 없으면 되묻기 답을 원 질문 뒤에 붙인 문장(또는 원문)을 쓴다.
    original(T3-103, 검색 거절 뒤 재작성): 다시 쓴 문장이 이것과 같으면 충분성 판단 없이 sufficiency "same"을 돌려준다
    (같은 문장으로 다시 찾아도 같은 거절이 나온다)."""
    fallback = source.split("\n")[-1].split(": ", 1)[-1]  # LLM 없이: 되묻기 답이면 원 질문 + 답, 아니면 원문
    if "되묻기에 대한 답" in source:
        fallback = " ".join(line.split(": ", 1)[-1] for line in source.split("\n"))
    got = safe(lambda: judge.rewrite(source, feedback)) if judge else None
    if got is not None and grounded(got.question, source, parse):
        question, by, thought = got.question, "llm", got.thought
    else:
        question, by, thought = fallback, "rule", "원문(·되묻기 답)을 그대로 이어 씀"
    if original is not None and same_text(question, original):
        return {"question": question, "by": by, "thought": thought, "sufficiency": "same", "sufficiency_by": "rule",
                "sufficiency_thought": "다시 쓴 문장이 원문과 같음 → 다시 찾지 않음", "missing": []}
    verdict = safe(lambda: judge.sufficiency(question)) if (judge and steps == "b") else None
    sufficient = verdict is None or verdict.action == "sufficient"
    return {"question": question, "by": by, "thought": thought,
            "sufficiency": "sufficient" if sufficient else "retry", "sufficiency_by": "llm" if verdict else "none",
            "sufficiency_thought": verdict.thought if verdict else "",
            "missing": [] if sufficient else list(verdict.missing)}


def review(text: str, source: dict | None, numbers_verified: bool | None, chart_drawn: bool,
           chart_available: bool, numbers_origin: str | None = None) -> dict:
    """답이 chatTemplate(실전 1 답 + 출처 줄)을 따르는가, 요청한 차트가 그려졌는가. 출처는 코드 citation만 붙인다."""
    src = Source.model_validate(source) if source else None
    checks: dict[str, Any] = {"numbers_verified": numbers_verified}
    # T3-103: 코드 검증을 거치지 않은 숫자는 통과시키지 않고 안내를 붙인다. 실전 1이 숫자 출처를 밝힌 답만 본다:
    # 모델이 쓴 숫자(numbers_origin "model"), 또는 코드 숫자인데 검증을 못 함. 출처를 모르면(None) 건드리지 않는다
    checks["numbers"] = not (numbers_origin == "model" or (numbers_origin == "code" and numbers_verified is False))
    if not checks["numbers"]:
        text = f"{text}\n\n{UNVERIFIED_TEXT}"
    cited = src is not None and src.survey_nm in text and src.tbl_nm in text
    checks["source"] = cited
    if src is not None and not cited:
        text = f"{text}\n\n출처: {src.citation()}"
    # 시각화할 수 없는 경우(차트 데이터 없음)는 통과로 본다. 요청했는데 못 그렸으면 chart_note가 이유를 말한다.
    checks["chart"] = chart_drawn or not chart_available
    ok = checks["source"] and checks["chart"] and checks["numbers"]
    thought = "" if ok else ", ".join(k for k in ("source", "chart", "numbers") if not checks[k]) + " 보완"
    return {"text": text, "review": checks, "ok": ok, "thought": thought}


def make_rewrite_queries_tool(judge: Judge | None, parse: Callable[[str], ParsedQuery],
                              parts: bool = False) -> BaseTool:
    """T3-72 rewrite_queries 툴: 검색용 · 계산용 문장을 한 번에 만든다(graph/queries.py). 결과와 artifact는 같은 dict다."""
    from kosis_agent.graph.queries import rewrite_queries as run  # queries가 react를 쓰므로 여기서 가져온다

    @tool("rewrite_queries", response_format="content_and_artifact")
    def rewrite_queries(question: str, previous_question: str | None = None) -> tuple[dict, dict]:
        """질문을 표 검색용 문장(search_query)과 계산용 문장(calc_query)으로 한 번에 다시 쓴다. 숫자 · 연도 · 지역 · 조건을
        지키지 못한 문장은 코드 검사가 버리고(search_dropped · calc_dropped에 이유), 그 단계는 원문을 쓴다.
        previous_question은 이어 묻는 턴의 직전 질문이다."""
        if parts:  # T3-73: 지표별 검색 문장(search_parts)도 같이 만든다
            out = run(question, judge=judge, parse=parse, previous=previous_question, parts=True)
        else:
            out = run(question, judge=judge, parse=parse, previous=previous_question)
        return out, out

    return rewrite_queries


def make_step_tools(*, judge: Judge | None, parse: Callable[[str], ParsedQuery], interpreter: Mode,
                    llm: LLMReader | None, splitter: SplitReader | None, steps: Steps,
                    regions_of: RegionsOf | None, rewrite_llm: bool = True,
                    split: bool = True) -> tuple[BaseTool, BaseTool, BaseTool]:
    """(classify_question, rewrite_question, review_answer). 결과(content)와 artifact는 같은 dict다.
    rewrite_llm=False(T3-72 재작성이 켜진 그래프)면 rewrite_question은 LLM 없이 되묻기 답 합치기(규칙)만 한다.
    split=False면 classify_question이 질문을 하위 질문으로 나누지 않는다."""

    @tool("classify_question", response_format="content_and_artifact")
    def classify_question(question: str, previous_question: str | None = None, previous_table: str | None = None,
                          pending_question: str | None = None, previous_multi: bool = False) -> tuple[dict, dict]:
        """사용자 질문을 분류한다: template(통계와 무관) · clarify(무엇을 찾는지 모름, missing = 빠진 지표·지역·기간) ·
        rewrite(다듬어야 검색 가능) · search. 직전 표를 다시 쓰는 턴(지시어·이월·차트만)인지, 하위 질문으로 나눌지도 정한다.
        previous_question·previous_table은 직전 턴의 질문·표, pending_question은 직전 턴에 되물은 질문이다.
        previous_multi는 직전 답이 표가 다른 하위 질문들로 나뉘었는지다."""
        out = classify(question, previous_question, previous_table, pending_question, judge=judge, parse=parse,
                       interpreter=interpreter, llm=llm, splitter=splitter, steps=steps, regions_of=regions_of,
                       previous_multi=previous_multi, split_on=split)
        return out, out

    @tool("rewrite_question", response_format="content_and_artifact")
    def rewrite_question(source: str, feedback: str | None = None, original: str | None = None) -> tuple[dict, dict]:
        """검색에 쓸 한 문장 질문으로 다시 쓰고, 그 문장으로 표를 찾을 수 있는지(sufficient | retry) 판단한다.
        다시 쓴 문장에는 source에 있는 숫자·시도·낱말만 쓴다. feedback은 이전 시도가 부족했던 이유다.
        original은 검색 거절 뒤 재작성일 때의 원문이다: 다시 쓴 문장이 그것과 같으면 판단하지 않고 same을 돌려준다."""
        out = rewrite(source, feedback, judge=judge if rewrite_llm else None, parse=parse, steps=steps,
                      original=original)
        return out, out

    @tool("review_answer", response_format="content_and_artifact")
    def review_answer(text: str, source: dict | None = None, numbers_verified: bool | None = None,
                      chart_drawn: bool = False, chart_available: bool = False,
                      numbers_origin: str | None = None) -> tuple[dict, dict]:
        """답 문장을 검수한다: 출처 줄(KOSIS / 조사명 / 통계표명)이 없으면 코드가 붙이고, 숫자 검증 결과와 차트가
        그려졌는지 기록한다. 숫자나 문장을 새로 만들지 않는다. numbers_origin(code | model | none)이 model이거나
        코드 숫자인데 검증을 못 했으면 그 사실을 알리는 고정 문장을 붙인다."""
        out = review(text, source, numbers_verified, chart_drawn, chart_available, numbers_origin)
        return out, out

    return classify_question, rewrite_question, review_answer
