"""파이프라인 판단 단계를 LangChain 툴로 감싼다 (T3-70).

T3-03까지는 이 단계들이 "툴로 만들면 agent 채점이 extra_call로 감점한다"는 이유로 노드 안에 숨어 있었다. 이제 모두
`execute_tool <name>` span(인자·결과)으로 남는다. 채점은 이 툴들을 "선택" 툴로 본다(evals/evaluators/agent/tools.py):
불러도 감점하지 않고, 결과를 만드는 툴(summarize_stat·make_chart·combine_values)을 필요 없이 부른 경우만 extra_call이다.

- classify_question  질문 분류(T3-102: 되묻기 · 즉답 · 검색): understand 판단(Qwen) · 후속 질문 규칙·이월 해석(read_turn, LLM 단계
                     포함). 표 개수는 정하지 않는다. 결과는 이번 턴 상태에 그대로 넣을 필드들이다.
- plan_tables        표 계획(T3-102): 1차 리랭커 상위 표 + 질문 → 단일표 · 다중표 · 질의 분해(Judge.plan, 분해는 split_question).
- rewrite_question   검색 문장 재작성(Judge.rewrite, grounded) + 충분성 판단(Judge.sufficiency).
- review_answer      코드 검수: 출처 줄(코드 citation)을 붙이고 숫자 검증·차트 여부를 기록한다. LLM 없음.

후보 검색(retrieve_candidates)은 retrieval/search.py에 있다. 툴은 숫자를 만들지 않는다. 노드는 툴 결과를 상태로 옮기기만
하므로 분기 로직은 T3-69와 같다.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from typing import Any

from langchain_core.tools import BaseTool, tool

from kosis_agent.graph.context import (NEW_QUESTION_CHARS, LLMReader, LLMReading, Mode, Reading, _carried_search,
                                       absolute_year, chart_request, leftover, read_turn, reading_fault,
                                       refers_to_previous_table)
from kosis_agent.graph.followup import RegionsOf, dangling_reference, follow_up, region_gap
from kosis_agent.graph.multiquery import SplitReader, split_question
from kosis_agent.graph.react import Judge, Steps, TurnStep, UnderstandStep, grounded, safe
from kosis_agent.retrieval.search import MAX_TOGETHER
from kosis_ai.schemas import Source
from kosis_rag.parse.schemas import ParsedQuery

STEP_TOOL_NAMES = ("classify_question", "rewrite_question", "retrieve_candidates", "review_answer", "rewrite_queries",
                   "plan_tables", "pick_key_fact")

# T3-103: 실전 1이 코드 검증을 거치지 않은 숫자로 답했을 때 붙이는 안내 (코드 고정 문장, 숫자 없음)
UNVERIFIED_TEXT = "※ 이 답의 숫자는 코드 검증을 거치지 않았어요. 출처 통계표의 원자료로 확인해 주세요."
# T3-100: 답이 질문의 요구를 다 덮지 못했을 때 붙이는 안내 (코드 고정 문장. 연도는 질문에 있던 것만 끼운다)
MISSING_TABLES_TEXT = "※ 함께 물은 통계표 가운데 일부를 읽지 못해, 일부 값만 답했어요."


def missing_years_text(years: list[str]) -> str:
    return f"※ 질문의 {', '.join(y + '년' for y in years)} 값은 이 답에 없어요."


def new_question_after_clarify(pending: str, reply: str, parse: Callable[[str], ParsedQuery]) -> bool:
    """되묻기 다음 턴의 말이 원 질문과 합칠 답이 아니라 새 질문인가 (T3-103).

    원 질문에 지표·지역·기간·분류가 하나도 없고(합쳐도 잃을 조건이 없음), 이번 말이 지표 + (지역 또는 기간)을
    갖춘 문장일 때만 True. 원 질문에 조건이 있으면("청년 통계 좀") 답("고용률, 서울, 2023년")과 합쳐야 하므로 False."""
    before, now = parse(pending), parse(reply)
    if before.measures or before.regions or before.period_start or before.period_end or before.dimensions:
        return False
    return bool(now.measures and (now.regions or now.period_start or now.period_end))


def typo_region(got: UnderstandStep, question: str, parse: Callable[[str], ParsedQuery]) -> dict | None:
    """T3-114: 27B가 지역 오타로 본 되묻기를 코드가 확인한다. 셋 다 맞을 때만 {"unclear", "guess"}, 아니면 None.
    (1) unclear_region이 질문에 글자 그대로 있다 (2) 실전 2 파서가 그 말을 지역으로 읽지 못한다(정상 지역을 오타로 몰지 않음)
    (3) region_guess는 파서가 지역으로 읽는 이름이다. 오타를 코드가 고치지 않는다 — 사용자에게 되묻는다."""
    unclear, guess = got.unclear_region, got.region_guess
    if got.action != "clarify" or not unclear or not guess or unclear not in question:
        return None
    guessed = parse(guess).regions
    if len(unclear) < 2 or parse(unclear).regions or not guessed:
        return None
    if set(guessed) <= set(parse(question).regions):
        return None  # 짐작한 지역이 질문에 이미 바르게 있음("광주"의 "주"를 짚은 경우)

    return {"unclear": unclear, "guess": guess}


def region_clarify_text(unclear: str, guess: str | None) -> str:
    """지역 오타 되묻기 문장(코드 고정, T3-114)."""
    if guess:
        return f"'{unclear}'은(는) {guess}을(를) 말씀하신 건가요? 맞으면 '네', 아니면 지역 이름을 알려 주세요."
    return f"'{unclear}'은(는) 어느 지역인지 알려 주세요."


YES = re.compile(r"^\s*(?:네|넵|예|응|어|맞아요?|맞습니다|맞아|그래요?|ㅇㅇ)\s*[.!~ ]*$")


def region_reply(pending: str, reply: str, region: dict, parse: Callable[[str], ParsedQuery]) -> str | None:
    """지역 오타 되묻기의 답으로 고친 원 질문. "네" → 짐작한 이름, 지역 이름만 답함 → 그 이름. 그 밖의 답은 None
    (지금의 되묻기 답 합치기로 간다)."""
    unclear, guess = region.get("unclear"), region.get("guess")
    if not unclear or unclear not in pending:
        return None
    if YES.match(reply) and guess:
        return pending.replace(unclear, guess)
    got = parse(reply)
    if got.regions and not got.measures and not (got.period_start or got.period_end):
        return pending.replace(unclear, ", ".join(got.regions))
    return None


def same_text(a: str, b: str) -> bool:
    """공백·끝 문장부호만 다른 같은 문장인가."""
    norm = lambda s: " ".join(s.split()).rstrip("?.!？。 ")  # noqa: E731
    return norm(a) == norm(b)


def relation_of(out: dict, question: str) -> str:
    """T3-108: 이번 턴이 이전 질문들을 잇는가. LLM 값이 아니라 classify가 끝낸 결과로 정한다(재검토 2 2번):
    차트만 → chart_only, 직전 표를 쓰거나 조건을 채운 문장으로 바뀌었으면 follow_up, 그 밖은 new.
    되묻기 답을 합친 턴(rewrite_source가 "원래 질문")은 합친 문장이 새 주제의 첫 질문이라 new다."""
    if out.get("chart_only"):
        return "chart_only"
    if out.get("reused_table") or out.get("carried_over") or out.get("sub_questions") or (
            out.get("resolved_question") not in (None, question)):
        return "follow_up"
    return "new"


def joint_reading(got: TurnStep, question: str, *, asked: str, previous: str, sources: str,
                  active_table: str | None, parse: Callable[[str], ParsedQuery], ops: bool = False) -> Reading:
    """T3-108 joint 판단의 해석 몫 → Reading. 지금 read_turn(llm 모드)의 규칙을 그대로 옮긴다(재검토 2 3번):
    - chart_only: 직전 표가 있으면 차트만, 없으면(검색 거절 뒤) 새 질문.
    - new: 사용자 원문으로 새로 찾는다(LLM 문장을 쓰지 않음).
    - follow_up: standalone 문장이 검사(verify_reading, sources = 직전 확정 질문 + 최근 원문 2개)를 넘으면 그 문장.
      못 넘거나 비었으면 지금 대체 경로(_carried_search: 지표 없는 짧은 말에 직전 질문을 붙임) → 원문.
      직전 표 재사용은 LLM 판단 또는 지시어("그 표에서")이고, 직전 표가 없으면 하지 않는다.
    ops = T3-131 AGENT_READING_OPS: 이번 질문에 계산 단서가 있으면 계산 낱말(퍼센트·비율·합계 등)을 검사에서 넘긴다.
    검사에서 떨어지면 돌려주는 Reading의 fault에 이유를 남긴다(기록용)."""
    kind = chart_request(question)[1]
    chart = got.chart_type or kind
    fresh = Reading(resolved_question=question, chart_type=kind)
    if got.relation == "chart_only":
        if not active_table:
            return fresh
        return Reading(use_previous_table=True, resolved_question=previous, chart_type=chart, chart_only=True, by="llm")
    if got.relation != "follow_up":
        return Reading(resolved_question=question, chart_type=chart, by="llm")
    standalone = got.standalone_question or ""
    checked = LLMReading(standalone_question=standalone, use_previous_table=got.use_previous_table, chart_type=chart)
    fault = reading_fault(checked, sources, asked, parse, ops) if standalone else "empty"
    if fault is not None:
        fallback = _carried_search(question, previous, parse, kind) or fresh
        return fallback.model_copy(update={"fault": fault})
    same = bool(active_table) and (got.use_previous_table or refers_to_previous_table(question))
    return Reading(use_previous_table=same, resolved_question=standalone, chart_type=chart, by="llm")


def classify(question: str, previous_question: str | None, previous_table: str | None, pending_question: str | None,
             *, judge: Judge | None, parse: Callable[[str], ParsedQuery], interpreter: Mode, llm: LLMReader | None,
             regions_of: RegionsOf | None, splitter: SplitReader | None = None, previous_multi: bool = False,
             history: list[str] | None = None, previous_result: str | None = None, today: date | None = None,
             pending_region: dict | None = None, reading_ops: bool = False) -> dict:
    """이번 턴의 분류에 relation(T3-108: new | follow_up | chart_only, 코드 최종 판정)을 더한다. 필드는 _classify.
    pending_region = 직전 턴이 지역 오타로 되물었으면 {"unclear", "guess"}(T3-114)."""
    kwargs = dict(judge=judge, parse=parse, interpreter=interpreter, llm=llm, regions_of=regions_of, splitter=splitter,
                  previous_multi=previous_multi, history=history, previous_result=previous_result, today=today,
                  reading_ops=reading_ops)
    fixed = (region_reply(pending_question, question, pending_region, parse)
             if pending_question and pending_region else None)
    if fixed is not None:
        # T3-114: 지역 오타 되묻기에 "네" · 지역 이름으로 답함 → 고친 원 질문을 처음 받은 질문처럼 다시 판단한다
        out = _classify(fixed, previous_question, previous_table, None, **kwargs)
        note = {"step": "understand", "action": "region_fixed", "by": "rule",
                "thought": f"지역 되묻기 답 → '{pending_region['unclear']}'을(를) 바꾼 원 질문: {fixed}"}
        out = {**out, "trace": [note, *out.get("trace", [])], "topic_entry": fixed}  # 주제 기록에 "네"가 아니라 고친 질문
        if out.get("intent") == "search" and not (out.get("carried_over") or out.get("reused_table")
                                                  or out.get("sub_questions")):
            # 새 질문 검색: 원문("네")이 아니라 고친 문장으로 찾고 계산한다(되묻기 답을 합친 재작성 턴과 같은 자리)
            out |= {"resolved_question": fixed, "rewritten": True,
                    "rewrite_source": f"원래 질문: {pending_question}\n되묻기에 대한 답: {question}"}
        elif out.get("intent") == "clarify" and not out.get("region_clarify"):
            out |= {"clarify_question": fixed}  # 또 되물으면 원 질문은 고친 문장이다(finalize의 pending_clarify)
        if out.get("rewritten") or out.get("intent") == "rewrite":
            return {**out, "relation": "new"}
        return {**out, "relation": relation_of(out, question)}
    out = _classify(question, previous_question, previous_table, pending_question, **kwargs)
    if out.get("intent") == "rewrite" and str(out.get("rewrite_source") or "").startswith("원래 질문"):
        return {**out, "relation": "new"}
    return {**out, "relation": relation_of(out, question)}


def _classify(question: str, previous_question: str | None, previous_table: str | None, pending_question: str | None,
              *, judge: Judge | None, parse: Callable[[str], ParsedQuery], interpreter: Mode, llm: LLMReader | None,
              regions_of: RegionsOf | None, splitter: SplitReader | None = None, previous_multi: bool = False,
              history: list[str] | None = None, previous_result: str | None = None,
              today: date | None = None, reading_ops: bool = False) -> dict:
    """이번 턴의 분류. 돌려주는 dict는 understand 노드가 이번 턴 상태(빈 상태 위)에 그대로 덮어쓰는 필드다(trace 포함).
    previous_multi = 직전 답이 표가 다른 하위 질문들이었나(T3-101). 그러면 previous_question은 원 질문 전체이고,
    이어 묻기가 지표 둘을 이으면 여기서 다시 나눈다(멀티턴 해석, splitter). 새 질문의 분해는 plan_tables가 한다(T3-102).
    history = T3-108 joint 모드의 이번 주제 사용자 원문 질문들(None이면 split = 지금 동작). joint는 이전 질문이 있고
    되묻기 다음 턴이 아닐 때만 한 번의 27B 판단(Judge.understand_turn)으로 행동과 해석을 같이 정한다. 그 판단이 없거나
    형식이 깨지면 지금 경로(understand → read_turn)로 간다. previous_result = 직전 결과 한 줄(outcome + 표 이름)."""
    note = None
    if pending_question:  # 되묻기 다음 턴: 원 질문 + 이번 답으로 다시 쓴다
        if not new_question_after_clarify(pending_question, question, parse):
            source = f"원래 질문: {pending_question}\n되묻기에 대한 답: {question}"
            return {"intent": "rewrite", "rewrite_source": source,
                    "trace": [{"step": "understand", "action": "rewrite", "by": "rule", "thought": "되묻기에 대한 답"}]}
        # T3-103: 원 질문에 잃을 조건이 없고 이번 말이 혼자 뜻이 통하는 질문이면 합치지 않고 새 질문으로 판단한다
        note = {"step": "understand", "action": "new_question", "by": "rule", "thought": "되묻기 다음 턴의 새 질문 → 합치지 않음"}
    joint_reading_ = None
    got = None
    if history and previous_question and judge and not pending_question and interpreter == "llm":
        # T3-108 joint: 상대 연도는 코드가 직전 연도에서 계산해 넣는다(재검토 2 1번, context._llm_first와 같음)
        asked = absolute_year(question, parse(previous_question), today) or question
        turn = safe(lambda: judge.understand_turn(asked, history, previous_question, previous_result))
        if turn is not None:
            # 낱말을 빌려 올 수 있는 곳: 직전 확정 질문 + 최근 원문 2개(오래된 턴의 지표가 이번 지표를 대신하지 않게, Review 3)
            sources = " ".join([previous_question, *history[-2:]])
            joint_reading_ = joint_reading(turn, question, asked=asked, previous=previous_question, sources=sources,
                                           active_table=previous_table, parse=parse, ops=reading_ops)
            if joint_reading_.fault:
                # T3-131 기록: 27B가 이어 묻기로 읽었는데 그 문장이 검사에서 떨어짐(대체 경로로 감). 걸린 이유를 남긴다
                rejected = {"step": "context", "action": "reading_rejected", "by": "rule",
                            "thought": f"27B relation {turn.relation} · 문장 검사 탈락 {joint_reading_.fault}"
                                       f" · 쓴 문장: {(turn.standalone_question or '')[:120]}"}
            got = UnderstandStep(thought=turn.thought, action=turn.action, kind=turn.kind, missing=turn.missing,
                                 unclear_region=turn.unclear_region, region_guess=turn.region_guess)
            if (got.action == "clarify" and turn.relation == "follow_up" and not typo_region(got, question, parse)
                    and joint_reading_.resolved_question != question):
                # 검사를 넘은 이어 묻기("그럼 남자만")는 지표가 없어도 되묻지 않는다(지금 코드 보정에 걸리지 않는 꼴)
                got = got.model_copy(update={"action": "search", "thought": got.thought + " · 이어 묻기 → 검색"})
    if got is None:
        # ReAct가 매 턴 먼저 판단한다(규칙 판단 없음). LLM이 없거나 장애면 search(= ReAct 전 동작, 범위 밖은 gate가 거절)
        got = safe(lambda: judge.understand(question, previous_question)) if judge else None
    decided, by = (got, "llm") if got is not None else (UnderstandStep(thought="판단 없음 → 검색", action="search"), "none")
    trace = [*([note] if note else []), {"step": "understand", "action": decided.action, "by": by, "thought": decided.thought}]
    if joint_reading_ is not None and joint_reading_.fault:  # T3-131: 되묻기·즉답으로 끝나는 턴에도 남긴다
        trace.append(rejected)
    if by == "llm" and (typo := typo_region(decided, question, parse)):
        # T3-114: 지역 오타는 고치지 않고 되묻는다(코드가 확인한 것만). 아래 "지표가 있으면 검색" 보정보다 먼저 본다
        trace.append({"step": "understand", "action": "clarify", "by": "rule",
                      "thought": f"지역 오타 확인: '{typo['unclear']}' → {typo['guess']}?"})
        return {"intent": "clarify", "missing": ["지역"], "region_clarify": {**typo, "question": question}, "trace": trace}
    if decided.action == "clarify" and (not decided.missing or parse(question).measures
                                        or len(leftover(question)) >= NEW_QUESTION_CHARS):
        # 되묻기는 무엇을 세는지 전혀 알 수 없는 짧은 말("통계 좀 보여줘", "그거 어때?")에만 남긴다. 빠진 슬롯을 말하지
        # 못했거나(T3-69), 지표 낱말이 있거나("인구", T3-95), 풀어 쓴 질문("해외로 나가서 안 돌아오는 사람이 얼마나 돼?",
        # 조건 표현을 지우고도 6자 이상)이면 검색으로 보낸다. 표가 없으면 검색 gate가 거절하고, 모호하면 실전 1이 되묻는다
        why = ("빠진 슬롯을 말하지 못한 clarify → 검색" if not decided.missing
               else "지표 낱말이 있는 clarify → 검색" if parse(question).measures else "풀어 쓴 질문의 clarify → 검색")
        decided = decided.model_copy(update={"action": "search"})
        trace.append({"step": "understand", "action": "search", "by": "rule", "thought": why})
    if (decided.action == "search" and not previous_question and not pending_question
            and dangling_reference(question, parse)):
        # T3-110 R4: 대화가 처음인데 앞 내용을 가리키는 말만 있음("작년 거랑 비교해줘"). 27B가 없는 직전 질문을 있다고 읽고
        # 검색하면 엉뚱한 표를 찾거나 "표를 찾지 못함"으로 끝난다(QA55 D06). 무엇을 찾는지 되묻는다.
        # 27B가 rewrite로 본 턴은 재작성·충분성 판단이 정한다(그 경로의 되묻기)
        decided = decided.model_copy(update={"action": "clarify", "missing": ["지표"]})
        trace.append({"step": "understand", "action": "clarify", "by": "rule", "thought": "직전 대화 없이 가리키는 말 → 되묻기"})
    if decided.action == "template":
        # 거절 이유는 실전 2 gate와 같은 out_of_scope(색인 밖). 종류는 template에 둔다
        return {"intent": "template", "template": decided.kind or "not_statistics", "refusal_reason": "out_of_scope",
                "trace": trace}
    if decided.action == "clarify":
        return {"intent": "clarify", "missing": list(decided.missing), "trace": trace}
    # search·rewrite: 직전 표를 다시 쓰는 턴(지시어·이월·차트만, T3-27)인지 본다.
    # 후속 질문 규칙(T3-60)이 먼저 보고, 해당하지 않으면 기존 해석(read_turn)이 정한다
    # T3-95: llm 모드(기본)는 후속 질문 규칙 없이 27B 해석기(read_turn)가 먼저 본다
    reading = joint_reading_
    if reading is None and previous_table and interpreter != "llm":
        reading = follow_up(question, previous_question, parse)
    if reading is None:
        reading = read_turn(question, active_table=previous_table, active_question=previous_question, parse=parse,
                            mode=interpreter, llm=llm, today=today, ops=reading_ops)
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
    # T3-102: 표가 몇 개 필요한가(단일표 · 다중표 · 질의 분해)는 여기서 정하지 않는다. 1차 리랭커 뒤 plan_tables가 정한다
    return {**base, "intent": "search", "trace": trace}


def plan(question: str, tables: list[str], *, judge: Judge | None, parse: Callable[[str], ParsedQuery],
         splitter: SplitReader | None, describe: Callable[[str], str] | None = None, split_on: bool = True) -> dict:
    """T3-102 표 계획: 질문 + 1차 리랭커 상위 표(tables, 키 순서 = 후보 순위) → route 하나.

    - single: 표 하나(지금 단일 경로). multi_table: plan_keys(후보 안에서 27B가 번호로 고른 표 2~3개)를 실전 1에 함께 넘긴다.
      decompose: 하위 질문은 분해기(split_question: 규칙, 애매하면 LLM + 검증)가 만든다. LLM이 하위 질문 문장을 새로 쓰지 않는다.
    - 27B가 없거나 장애면, 또는 후보가 없으면 지금 동작: 분해기가 둘 이상으로 나누면 decompose, 아니면 single.
    - 27B 판단이 쓸 수 없는 값이면(번호가 후보 밖·중복, 2~3개 아님, 분해기가 못 나눔) single로 간다.
    - split_on=False(l3 계산 평가)면 decompose로 가지 않는다: 분해기를 부르지 않고 single로 간다(multi_table은 그대로).
    결과 dict는 plan 노드가 이번 턴 상태에 그대로 넣는 필드다(trace 항목 하나 포함)."""
    describe = describe or (lambda key: key)
    got = safe(lambda: judge.plan(question, [describe(k) for k in tables])) if judge and tables else None
    route, by, thought, keys, subs, op, split_by = "single", "llm" if got else "rule", got.thought if got else "", [], [], None, None
    want = got.route if got else None
    if want in (None, "decompose") and not split_on:
        thought += " · 질문 나누기 꺼짐 → single"
    elif want in (None, "decompose"):
        split = split_question(question, parse, splitter)
        if len(split.sub_questions) > 1:
            route, subs, op, split_by = "decompose", split.sub_questions, split.op, split.by
        elif want == "decompose":
            thought += " · 분해기가 나누지 못함 → single"
    elif want == "multi_table":
        chosen = list(dict.fromkeys(tables[n - 1] for n in got.tables if isinstance(n, int) and 1 <= n <= len(tables)))
        if 2 <= len(chosen) == len(got.tables) <= MAX_TOGETHER:
            route, keys = "multi_table", chosen
        else:
            thought += f" · 표 번호 {got.tables}를 쓸 수 없음 → single"
    if not got and split_on:
        thought = f"판단 없음 → 규칙 분해 {'하위 질문 ' + str(len(subs)) + '개' if subs else '없음'}"
    return {"route": route, "plan_keys": keys or None, "sub_questions": subs, "combine_op": op, "split_by": split_by,
            "by": by, "thought": thought.strip(" ·"), "tables": tables}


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
           chart_available: bool, numbers_origin: str | None = None, missing_years: list[str] | None = None,
           missing_tables: int = 0) -> dict:
    """답이 chatTemplate(실전 1 답 + 출처 줄)을 따르는가, 요청한 차트가 그려졌는가. 출처는 코드 citation만 붙인다."""
    src = Source.model_validate(source) if source else None
    checks: dict[str, Any] = {"numbers_verified": numbers_verified}
    # T3-103: 코드 검증을 거치지 않은 숫자는 통과시키지 않고 안내를 붙인다. 실전 1이 숫자 출처를 밝힌 답만 본다:
    # 모델이 쓴 숫자(numbers_origin "model"), 또는 코드 숫자인데 검증을 못 함. 출처를 모르면(None) 건드리지 않는다
    checks["numbers"] = not (numbers_origin == "model" or (numbers_origin == "code" and numbers_verified is False))
    if not checks["numbers"]:
        text = f"{text}\n\n{UNVERIFIED_TEXT}"
    # T3-100: 질문이 요구한 연도·표를 답이 다 덮었는가(graph/coverage.py가 계산해 넘긴다). 덜 덮은 답을 숨기지 않고 밝힌다
    checks["coverage"] = not missing_years and not missing_tables
    if missing_years:
        text = f"{text}\n\n{missing_years_text(missing_years)}"
    if missing_tables:
        text = f"{text}\n\n{MISSING_TABLES_TEXT}"
    cited = src is not None and src.survey_nm in text and src.tbl_nm in text
    checks["source"] = cited
    if src is not None and not cited:
        text = f"{text}\n\n출처: {src.citation()}"
    # 시각화할 수 없는 경우(차트 데이터 없음)는 통과로 본다. 요청했는데 못 그렸으면 chart_note가 이유를 말한다.
    checks["chart"] = chart_drawn or not chart_available
    ok = checks["source"] and checks["chart"] and checks["numbers"] and checks["coverage"]
    thought = "" if ok else ", ".join(k for k in ("source", "chart", "numbers", "coverage") if not checks[k]) + " 보완"
    return {"text": text, "review": checks, "ok": ok, "thought": thought}


def _shown(value: float, unit: str | None) -> str:
    text = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}".rstrip("0").rstrip(".")
    return f"{text}{unit or ''}"


def key_fact_cards(answer: dict) -> list[tuple[str, str]]:
    """(fact id, 카드) — 답 문장이 인용한 숫자 fact를 나온 순서대로. 카드는 그 숫자 앞의 답 문장 조각(무엇의 값인지)과
    값 · 단위, 계산한 값이면 '(계산)'. 값이 없는 칸(기호)은 뺀다. 숫자는 실전 1 fact 그대로이고 새로 만들지 않는다."""
    facts = {f["id"]: f for f in (answer.get("result") or {}).get("facts") or []}
    out, before = [], ""
    for part in answer.get("parts") or []:
        if part.get("kind") == "text":
            before = part.get("text") or ""
            continue
        fact = facts.get(part.get("fact_id"))
        if fact is None or fact.get("value") is None or any(fid == fact["id"] for fid, _ in out):
            before = ""
            continue
        said = before.strip().strip(",.·:(").strip()
        said = said.rsplit("\n", 1)[-1].strip()
        if not said and not fact.get("derivation"):  # T3-132: "각각 A건, B건"의 B처럼 앞말이 없으면 그 칸의 이름을 쓴다
            said = " ".join(str(v) for v in (fact.get("dims") or {}).values())
        card = " ".join(x for x in (said, _shown(fact["value"], fact.get("unit")),
                                    "(계산)" if fact.get("derivation") else "") if x)
        out.append((fact["id"], card))
        before = ""
    return out


def key_fact(question: str, answer: dict, *, judge: Judge | None) -> dict:
    """핵심 수치로 보일 fact 하나(12/3 QA). 숫자가 하나면 그것, 둘 이상이면 판단 모델(가벼운 8B)이 번호를 고른다.
    판단이 없거나 실패하거나 번호가 목록 밖이면 None(화면은 이전처럼 첫 숫자를 보인다)."""
    cards = key_fact_cards(answer)
    if not cards:
        return {"fact_id": None, "by": "none", "thought": "인용한 숫자 없음"}
    if len(cards) == 1:
        return {"fact_id": cards[0][0], "by": "rule", "thought": "숫자 하나"}
    got = safe(lambda: judge.key_fact(question, [c for _, c in cards])) if judge else None
    if got is None:
        return {"fact_id": None, "by": "none", "thought": "판단 없음 → 첫 숫자"}
    if not 1 <= got.fact <= len(cards):
        why = f"고르지 않음({got.kind})" if got.fact == 0 else f"번호 {got.fact}가 목록 밖"  # T3-132: 0 = 고를 수 없음
        return {"fact_id": None, "by": "llm", "thought": f"{why} → 첫 숫자"}
    thought = f"{got.kind}: {got.thought}" if got.kind else got.thought
    return {"fact_id": cards[got.fact - 1][0], "by": "llm", "thought": thought}


def picked_key(spans: list[dict], answer: dict) -> str | None:
    """T3-117(STAT_ANSWER_PICK=on): 실전 1이 답 문장을 쓰기 전에 고른 핵심 수치(span "answer_pick"의 pick.key, 적용된 것만).
    그 fact가 답 문장에 인용되지 않았으면(대체 챗봇 답, 번호를 다시 매긴 per_table 답 등) None. T3-132부터 pick_key_fact가
    고르지 못했을 때만 쓴다(최종 답을 본 선택이 먼저)."""
    attrs = next((s.get("attributes") or {} for s in reversed(spans or []) if s.get("name") == "answer_pick"), {})
    key = attrs.get("pick.key") if attrs.get("pick.applied") else None
    cited = {p.get("fact_id") for p in answer.get("parts") or [] if p.get("kind") == "fact"}
    return key if key in cited else None


def compose_reasons(spans: list[dict]) -> list[str]:
    """T3-117: 실전 1 verify가 답 문장을 돌려보낸 이유(span "verify"의 verify.reasons, STAT_ANSWER_PICK가 off가 아닐 때만 남음)."""
    return [s["attributes"]["verify.reasons"] for s in spans or []
            if s.get("name") == "verify" and (s.get("attributes") or {}).get("verify.reasons")]


def make_pick_key_fact_tool(judge: Judge | None) -> BaseTool:
    """pick_key_fact 툴(12/3 QA): 답이 인용한 숫자 가운데 질문이 묻는 값 하나. 결과와 artifact는 같은 dict다."""

    @tool("pick_key_fact", response_format="content_and_artifact")
    def pick_key_fact(question: str, answer: dict) -> tuple[dict, dict]:
        """실전 1 답(answer: StatAnswer JSON)이 인용한 숫자 가운데 화면의 핵심 수치로 보일 값 하나의 fact id를 질문 유형에
        맞게 고른다: 비교 → 차이, 배수 → 몇 배, 우열·순위 → 해당하는 곳의 값, 증감 → 변화량·증감률, 비중 → %, 집계 →
        합계·평균, 단일 → 그 값. 숫자·문장을 새로 만들거나 고치지 않는다. 고르지 못하면 fact_id는 None."""
        out = key_fact(question, answer, judge=judge)
        return out, out

    return pick_key_fact


def make_rewrite_queries_tool(judge: Judge | None, parse: Callable[[str], ParsedQuery],
                              parts: bool = False, today: date | None = None) -> BaseTool:
    """T3-72 rewrite_queries 툴: 검색용 문장을 만든다(graph/queries.py). 결과와 artifact는 같은 dict다."""
    from kosis_agent.graph.queries import rewrite_queries as run  # queries가 react를 쓰므로 여기서 가져온다

    @tool("rewrite_queries", response_format="content_and_artifact")
    def rewrite_queries(question: str, previous_question: str | None = None) -> tuple[dict, dict]:
        """질문을 표 검색용 문장(search_query)으로 다시 쓴다. 숫자 · 연도 · 지역을 원문과 다르게 쓴 문장도 검색에 쓰고,
        코드 검사가 걸린 이유를 search_flagged에 남긴다(문장이 비었거나 여러 줄이거나 지나치게 길면 "form"으로 버리고 원문을 쓴다).
        계산용 문장은 만들지 않는다(계산은 고른 표의 이름으로 다시 쓴다). previous_question은 이어 묻는 턴의 직전 질문이다."""
        if parts:  # T3-73: 지표별 검색 문장(search_parts)도 같이 만든다
            out = run(question, judge=judge, parse=parse, previous=previous_question, parts=True, today=today)
        else:
            out = run(question, judge=judge, parse=parse, previous=previous_question, today=today)
        return out, out

    return rewrite_queries


def make_step_tools(*, judge: Judge | None, parse: Callable[[str], ParsedQuery], interpreter: Mode,
                    llm: LLMReader | None, splitter: SplitReader | None, steps: Steps,
                    regions_of: RegionsOf | None, rewrite_llm: bool = True,
                    describe: Callable[[str], str] | None = None, split: bool = True,
                    joint: bool = False, today: date | None = None,
                    reading_ops: bool = False) -> tuple[BaseTool, BaseTool, BaseTool, BaseTool]:
    """(classify_question, rewrite_question, review_answer, plan_tables). 결과(content)와 artifact는 같은 dict다.
    joint = T3-108 이어 묻기를 행동 판단과 한 번에(AGENT_UNDERSTAND=joint). False면 history를 받아도 쓰지 않는다.
    describe = 표 키 → 표 계획 판단이 읽는 표 카드(None이면 키 그대로).
    표 계획의 27B 판단은 steps b에서만 쓴다(지금까지의 분해 검토 자리). 그 밖에는 규칙 분해로 정한다.
    split=False면 plan_tables가 질문을 하위 질문으로 나누지 않는다(l3 계산 평가).
    rewrite_llm=False(T3-72 재작성이 켜진 그래프)면 rewrite_question은 LLM 없이 되묻기 답 합치기(규칙)만 한다."""

    @tool("classify_question", response_format="content_and_artifact")
    def classify_question(question: str, previous_question: str | None = None, previous_table: str | None = None,
                          pending_question: str | None = None, previous_multi: bool = False,
                          history: list[str] | None = None, previous_outcome: str | None = None,
                          pending_region: dict | None = None) -> tuple[dict, dict]:
        """사용자 질문을 분류한다: template(즉답: 통계와 무관) · clarify(되묻기: 무엇을 찾는지 모름, missing = 빠진 지표·지역·기간) ·
        search(검색. 다듬어야 검색 가능하면 rewrite). 직전 표를 다시 쓰는 턴(지시어·이월·차트만)인지도 정한다.
        표가 몇 개 필요한지(나눌지)는 정하지 않는다(plan_tables). relation은 이번 턴이 이전 질문들을 잇는가다(new · follow_up · chart_only).
        previous_question·previous_table은 직전 턴의 질문·표, pending_question은 직전 턴에 되물은 질문이다.
        previous_multi는 직전 답이 표가 다른 하위 질문들로 나뉘었는지다(그 이어 묻기는 여기서 다시 나눈다, T3-101).
        history·previous_outcome은 이번 주제의 사용자 질문들(오래된 순)과 직전 턴 결과다(있으면 이어 묻기를 한 번에 판단, T3-108).
        pending_region은 직전 턴이 지역 오타로 되물었을 때의 {"unclear", "guess"}다(T3-114)."""
        result = None
        if history:
            table = (describe(previous_table) if describe else previous_table) if previous_table else None
            name = (table or "").splitlines()[0][:80] if table else None
            result = " ".join(x for x in (previous_outcome or "", f"(표: {name})" if name else "") if x) or None
        out = classify(question, previous_question, previous_table, pending_question, judge=judge, parse=parse,
                       interpreter=interpreter, llm=llm, splitter=splitter, regions_of=regions_of,
                       previous_multi=previous_multi, history=history if joint else None, previous_result=result,
                       today=today, pending_region=pending_region, reading_ops=reading_ops)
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
                      numbers_origin: str | None = None, missing_years: list[str] | None = None,
                      missing_tables: int = 0) -> tuple[dict, dict]:
        """답 문장을 검수한다: 출처 줄(KOSIS / 조사명 / 통계표명)이 없으면 코드가 붙이고, 숫자 검증 결과와 차트가
        그려졌는지 기록한다. 숫자나 문장을 새로 만들지 않는다. numbers_origin(code | model | none)이 model이거나
        코드 숫자인데 검증을 못 했으면 그 사실을 알리는 고정 문장을 붙인다. missing_years·missing_tables(T3-100)는 질문이
        요구했는데 답에 없는 연도·읽지 못한 표 수이고, 있으면 그 사실을 알리는 고정 문장을 붙인다."""
        out = review(text, source, numbers_verified, chart_drawn, chart_available, numbers_origin, missing_years,
                     missing_tables)
        return out, out

    planner = judge if steps == "b" else None

    @tool("plan_tables", response_format="content_and_artifact")
    def plan_tables(question: str, tables: list[str]) -> tuple[dict, dict]:
        """검색 1차 리랭커가 고른 상위 후보 표(tables, 순위 순)와 질문을 보고 답에 필요한 표 계획을 정한다:
        single(표 하나) · multi_table(질문 하나에 서로 다른 표 2~3개를 함께 읽음, plan_keys = 후보 안의 그 표들) ·
        decompose(따로 답할 하위 질문 둘 이상, sub_questions). 숫자·표 키를 새로 만들지 않는다."""
        out = plan(question, tables, judge=planner, parse=parse, splitter=splitter, describe=describe, split_on=split)
        return out, out

    return classify_question, rewrite_question, review_answer, plan_tables
