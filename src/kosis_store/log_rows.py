"""One agent turn -> the values of one request_logs row (plans/T3-36.md, docs/log-schema.md 2.1).

The service already records each turn as OTel spans (kosis_agent.observability.tracing, T3-30~32): a root
`invoke_agent` span with the turn's outcome, node spans, `execute_tool <tool>` spans and `chat <model>` spans with token
counts. row_from_turn reads those finished spans and the turn's ChatResult; it does not trace anything itself. When to
call it and where to write the row is the collector's job (KOS-170). The steps are read to fill failed_stage and the LLM
totals and are not stored: step timings go to Prometheus as metrics (log version 3, docs/log-schema.md 10).

The names below are the tracing module's. They are repeated here so the store does not import the agent package;
tests/test_log_schema.py checks they still match.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from kosis_store.log_models import (LOG_VERSION, RETRY_KINDS, SPAN_ERROR_MAX, SPAN_NAME_MAX, SPAN_TEXT_MAX, UNKNOWN_REASON,
                                    clean_spans, failed_stage)
from kosis_store.masking import mask

ROOT_SPAN = "invoke_agent"
TOOL_PREFIX = "execute_tool "
CHAT = "chat"  # gen_ai.operation.name of every LLM call span: the eval ops count LLM calls the same way (T3-31)
MAX_DETAIL_KEYS = 10  # table keys kept per list in a span detail (retrieve_candidates shows 10)
SLOT_NAMES = ("지표", "지역", "기간")  # the only values a missing-slot list may hold (step_tools prompt)
CONVERSATION_ID_MAX = 64  # request_logs.conversation_id is VARCHAR(64); a sha256 hex digest is exactly 64

# The stage a span belongs to: its own name, else the nearest ancestor's. Main graph nodes and the tools (step tools
# classify_question · rewrite_question · review_answer fall to "agent"); phase 1 and 2 nodes inside a tool take the
# tool's stage. T3-73: the ReAct graph's nodes understand / rewrite / rewrite_after_search / review are agent steps.
STAGES = {
    "search": "search", "search_tables": "search",
    "candidates": "search", "retrieve_candidates": "search",  # T3-70: the candidate half of the search is a tool too
    "statistics": "stat", "summarize_stat": "stat",
    "chart": "chart", "make_chart": "chart",
    "context": "agent", "multi": "agent", "finalize": "agent",  # "multi" = T3-126 이전 기록
    "sub_search": "search", "multi_join": "agent", "sub_answer": "stat", "multi_merge": "agent",  # T3-126: 질의 분해 Send 분기
    "understand": "agent", "rewrite": "agent", "rewrite_after_search": "agent", "review": "agent",
    "plan": "agent", "plan_tables": "agent", "pick_key_fact": "agent",  # T3-102: the table plan is an agent judgement on the search candidates
}


def _key(span) -> str:
    return span.name[len(TOOL_PREFIX):] if span.name.startswith(TOOL_PREFIX) else span.name


def _kind(span) -> str:
    op = (span.attributes or {}).get("gen_ai.operation.name")
    return "llm" if op == CHAT else "tool" if op == "execute_tool" else "node"


def _ms(span) -> int | None:
    if span.start_time is None or span.end_time is None:
        return None
    return round((span.end_time - span.start_time) / 1e6)


def _stage(span, by_id: dict[int, Any]) -> str:
    while span is not None:
        if (stage := STAGES.get(_key(span))) is not None:
            return stage
        span = by_id.get(span.parent.span_id) if span.parent is not None else None
    return "agent"


def step_spans(spans: Iterable, root) -> list[dict]:
    """The turn's spans under `root` as log steps (SPAN_KEYS only), in start order.

    Side effects: none.
    """
    by_id = {s.context.span_id: s for s in spans}
    steps = []
    for span in sorted(by_id.values(), key=lambda s: s.start_time or 0):
        if span is root or span.context.trace_id != root.context.trace_id:
            continue
        a = span.attributes or {}
        steps.append({
            "name": span.name, "kind": _kind(span), "stage": _stage(span, by_id), "ms": _ms(span),
            "status": "error" if span.status.status_code.name == "ERROR" else "ok",
            "error_type": a.get("error.type"), "model": a.get("gen_ai.request.model"),
            "input_tokens": a.get("gen_ai.usage.input_tokens"), "output_tokens": a.get("gen_ai.usage.output_tokens"),
        })
    return clean_spans(steps)


def _outcome(root, result: dict | None, aborted: bool) -> str:
    if aborted:
        return "aborted"
    if outcome := (root.attributes or {}).get("kosis.outcome"):
        return outcome
    if root.status.status_code.name == "ERROR":
        return "error"
    return (result or {}).get("outcome") or "error"


def _conversation_id(value) -> str:
    """The thread id as stored. The client may send any string as thread_id, so one longer than the column becomes its
    sha256 hex digest (64 chars): still one value per conversation, and the row is not rejected."""
    text = str(value)
    if len(text) <= CONVERSATION_ID_MAX:
        return text
    return hashlib.sha256(text.encode()).hexdigest()


def row_from_turn(spans: Iterable, result: dict | None, *, aborted: bool = False, first_token_ms: int | None = None,
                  question: str | None = None, session_id=None, is_member: bool = False, is_internal: bool = False,
                  input_method: str = "direct", prev_request_id: str | None = None) -> dict:
    """The request_logs values of one turn.

    spans: the finished spans of the turn (ReadableSpan, e.g. from a SpanProcessor), root `invoke_agent` included.
    result: the turn's ChatResult as a dict (model_dump), None when the turn raised before it had one.
    aborted: the client left before the answer ended (the stream was closed).
    question: the text already masked by the collector; dropped for harness traffic (is_internal).
    Raises ValueError when the spans hold no turn root, or the root has no conversation id or turn index.

    Side effects: none.
    """
    spans = list(spans)
    root = next((s for s in spans if s.name == ROOT_SPAN), None)
    if root is None:
        raise ValueError(f"no {ROOT_SPAN} span: not a service turn")
    a = root.attributes or {}
    for name in ("gen_ai.conversation.id", "kosis.turn.index"):
        if a.get(name) is None:  # a row with a made-up conversation or turn would silently join the wrong question
            raise ValueError(f"{ROOT_SPAN} span has no {name}")
    r = result or {}
    steps = step_spans(spans, root)
    outcome = _outcome(root, result, aborted)

    reason = a.get("kosis.no_answer_reason") or r.get("no_answer_reason")
    if outcome == "error":
        # T3-73: the error code (backend/app/errors.py) the service left on the root; older spans carry only the class
        reason = a.get("kosis.error.code") or a.get("error.type") or reason
    if outcome == "refused" and not reason:
        reason = UNKNOWN_REASON

    # An aborted turn did not fail: closing the stream (GeneratorExit) can end the running node span as an error,
    # which would count the user's leaving as a failed stage.
    stage = None if outcome == "aborted" else failed_stage(steps)
    if stage is None and outcome == "refused":  # nothing raised: the refusal came from the gate or from phase 1
        stage = "stat" if r.get("answer_origin") == "stat" else "search"

    key = r.get("table_key")
    picked = [c for c in r.get("picked") or [] if c.get("key") == key]  # no match: no survey name, not another table's
    llm = [s for s in steps if s["kind"] == "llm"]
    text = None if is_internal else question
    return {
        "request_id": format(root.context.trace_id, "032x"),
        "conversation_id": _conversation_id(a["gen_ai.conversation.id"]),
        "turn_index": int(a["kosis.turn.index"]),
        "prev_request_id": prev_request_id,
        "retry_of": str(a["kosis.turn.retry_of"])[:32] if a.get("kosis.turn.retry_of") else None,  # T3-68
        # only with a retry_of, and only a known kind (the column CHECK); an old client sends none: NULL, counted as user
        "retry_kind": (a.get("kosis.turn.retry_kind") if a.get("kosis.turn.retry_of")
                       and a.get("kosis.turn.retry_kind") in RETRY_KINDS else None),
        "session_id": session_id,
        "is_member": is_member,
        "is_internal": is_internal,
        "input_method": input_method,
        "question": text,
        "question_len": len(question) if question is not None else None,
        "outcome": outcome,
        "reason_code": reason,
        "failed_stage": stage,
        "picked_key": key,
        "survey_name": picked[0].get("survey_name") if key and picked else None,
        "has_numbers": outcome == "answered" and r.get("stat_answer") is not None,
        "has_chart": r.get("chart") is not None,
        "latency_ms": _ms(root),
        "first_token_ms": first_token_ms,
        "llm_calls": len(llm),
        "input_tokens": sum(s.get("input_tokens", 0) for s in llm),
        "output_tokens": sum(s.get("output_tokens", 0) for s in llm),
        "rewrite_kind": rewrite_kind(result),
        "interpreted_by": r.get("interpreted_by") if result is not None else None,
        **answer_from_turn(result, is_internal=is_internal),
        "log_version": LOG_VERSION,
    }


# ---------------------------------------------------------------- what the turn answered (T3-99)
ANSWER_TEXT_MAX = 8000  # characters of the masked answer kept; a longer one is cut (answers run a few hundred)
ANSWER_FACTS_MAX = 30  # facts kept per answer (a ranking answer can carry dozens)
CHART_PERIODS_MAX = 60  # period codes kept per chart series (enough to see annual and monthly codes side by side)
FACT_KEYS = ("id", "value", "unit", "period", "dims", "derivation", "measure_kind")


def _answer_facts(answer: dict | None) -> list[dict]:
    """The facts a StatAnswer (model_dump) computed, allowed keys only. A fact's note and raw cell text are left out."""
    facts = ((answer or {}).get("result") or {}).get("facts") or []
    return [{k: f.get(k) for k in FACT_KEYS if f.get(k) is not None} for f in facts[:ANSWER_FACTS_MAX]]


def _answer_source(answer: dict | None) -> dict | None:
    src = (answer or {}).get("source")
    return {k: src.get(k) for k in ("org_id", "tbl_id", "survey_nm", "tbl_nm")} if src else None


def _answer_chart(chart: dict | None) -> dict | None:
    """The chart's shape, not its drawing data: kind, unit and per series the point count and period codes.
    The title and the drawn values are left out: the shape is enough to see a wrong unit or mixed periods."""
    if not chart:
        return None
    series = []
    for s in chart.get("series") or []:
        points = s.get("points") or []
        series.append({"name": s.get("name"), "points": len(points),
                       "periods": [p.get("period") or p.get("label") for p in points][:CHART_PERIODS_MAX]})
    return {"kind": chart.get("kind"), "unit": chart.get("unit"), "series": series}


def answer_from_turn(result: dict | None, *, is_internal: bool = False) -> dict:
    """The answer_text and answer_detail values of one turn (plans/T3-99.md option B).

    answer_text: the answer, refusal or clarifying sentence the user saw (ChatResult.answer, source line included),
    with the chart note on the next line, masked. answer_detail: allowed keys only, no free text: where the answer came
    from, the table, the facts code computed (value, unit, period, classification), the chart's kind, unit and period
    codes, the review checks (booleans) and, for a multi-query turn, each sub-answer's table and facts without its
    sub-question. Both are None for harness and team traffic (a fact's value can equal a golden answer) and for a turn
    that ended before it had a result. Side effects: none.
    """
    if is_internal or result is None:
        return {"answer_text": None, "answer_detail": None}
    text = result.get("answer") or ""
    if note := result.get("chart_note"):
        text = f"{text}\n{note}" if text else note
    stat = result.get("stat_answer") or {}
    review = result.get("review") or {}
    detail = {
        "origin": result.get("answer_origin"),
        "outcome": result.get("outcome"),
        "table_key": result.get("table_key"),
        "source": _answer_source(stat),
        "facts": _answer_facts(stat),
        "numbers_verified": stat.get("numbers_verified") if stat else None,
        "defaults": stat.get("default_applied") or None if stat else None,
        "chart": _answer_chart(result.get("chart")),
        "review": {k: v for k, v in review.items() if isinstance(v, bool) or v is None} or None,
        "subs": [{"table_key": sub.get("table_key"), "outcome": sub.get("outcome"), "reason": sub.get("reason"),
                  "facts": _answer_facts(sub.get("answer"))} for sub in result["sub_results"]]
        if result.get("sub_results") is not None else None,
    }
    return {"answer_text": mask(text)[:ANSWER_TEXT_MAX] if text else None,
            "answer_detail": {k: v for k, v in detail.items() if v not in (None, [], {})}}


# ---------------------------------------------------------------- rewritten questions (T3-50)
def rewrite_kind(result: dict | None) -> str | None:
    """How the agent read the turn's question, from the finished ChatResult (plans/T3-50.md, first match wins).

    - chart_only: answer_origin "chart". Its resolved_question is a copy of the earlier question, not a rewrite.
    - multi: sub_results is set (the sub-questions are the rewrites; resolved_question holds the whole question, T3-101).
    - carry_over: resolved_question differs from the question. reused_table is not read: a carry-over turn whose earlier
      table refused searches again with the rewritten question and ends with reused_table False.
    - reference: reused_table without a rewrite ("그 표에서 ...").
    - new: everything else. A multi-query turn whose sub-questions all found the same table runs as one question and has
      no sub_results, so it is "new" (the graph does not hand its sub-questions out).
    None when the turn raised before it had a result. Side effects: none.
    """
    if result is None:
        return None
    if result.get("answer_origin") == "chart":
        return "chart_only"
    if result.get("sub_results") is not None:
        return "multi"
    resolved = result.get("resolved_question")
    if resolved and resolved != result.get("question"):
        return "carry_over"
    return "reference" if result.get("reused_table") else "new"


def rewrite_rows(request_id: str, result: dict | None, *, is_internal: bool = False) -> list[dict]:
    """The request_rewrites rows of one turn: the masked standalone question of a carry-over turn, or one row per
    sub-question of a multi-query turn. No rows for other turns, and none for harness traffic (no text is kept for it).

    The ChatResult text is not masked yet, and a rewrite can carry words of the earlier question, so mask() runs here.
    Side effects: none.
    """
    if is_internal:
        return []
    kind = rewrite_kind(result)
    if kind == "carry_over":
        texts = [("resolved", result["resolved_question"])]
    elif kind == "multi":
        texts = [("sub_question", s.get("question")) for s in result["sub_results"] if s.get("question")]
    else:
        return []
    rows = []
    for seq, (text_kind, raw) in enumerate(texts):
        masked = mask(raw)
        rows.append({"request_id": request_id, "seq": seq, "kind": text_kind, "text": masked, "text_len": len(masked)})
    return rows


# ---------------------------------------------------------------- the spans of a turn (T3-72)
def _keys(items, limit: int = MAX_DETAIL_KEYS) -> list[str]:
    return [str(c["key"]) for c in (items or [])[:limit] if isinstance(c, dict) and c.get("key")]


def _scored(items, limit: int = MAX_DETAIL_KEYS) -> list[list]:
    """[key, score] of each candidate: the retriever score is the search's own number, not a statistic."""
    return [[str(c["key"]), round(c["score"], 3) if isinstance(c.get("score"), (int, float)) else None]
            for c in (items or [])[:limit] if isinstance(c, dict) and c.get("key")]


def _pick(d: dict, *names: str) -> dict:
    return {n: d[n] for n in names if d.get(n) is not None}


def _classify(args: dict, out: dict) -> tuple[dict, list[str]]:
    trace = [t for t in out.get("trace") or [] if isinstance(t, dict)]
    detail = {
        **_pick(args, "previous_table"),
        "had_previous": bool(args.get("previous_question")),
        "had_pending": bool(args.get("pending_question")),
        **_pick(out, "intent", "interpreted_by", "reused_table", "carried_over", "chart_requested", "chart_type",
                "chart_only", "template", "refusal_reason", "combine_op", "split_by"),
        "missing": [m for m in out.get("missing") or [] if m in SLOT_NAMES],
        "n_sub_questions": len(out.get("sub_questions") or []),
        "steps": [_pick(t, "step", "action", "by") for t in trace],
    }
    # T3-98: the sub-questions first, so the 2000-character cut never drops them. They are kept here even when they all
    # find the same table (multi_node then answers the whole question once and the turn row says "new").
    texts = [f"sub_question {i + 1}: {q}" for i, q in enumerate(out.get("sub_questions") or []) if isinstance(q, str)]
    texts += [f"{t.get('step')}: {t['thought']}" for t in trace if t.get("thought")]
    if out.get("resolved_question") and out.get("carried_over"):
        texts.append(f"resolved: {out['resolved_question']}")
    return detail, texts


def _rewrite(args: dict, out: dict) -> tuple[dict, list[str]]:
    detail = {"had_feedback": bool(args.get("feedback")), **_pick(out, "by", "sufficiency", "sufficiency_by"),
              "missing": [m for m in out.get("missing") or [] if m in SLOT_NAMES]}
    texts = [f"{k}: {out[k]}" for k in ("question", "thought", "sufficiency_thought") if out.get(k)]
    return detail, texts


QUERY_DROPS = ("form", "year", "number", "region", "condition", "count")  # kosis_agent.graph.queries check codes
QUERY_USED_NOT = ("form", "count")  # T3-113: the codes for which the sentence is still dropped


def _rewrite_queries(args: dict, out: dict) -> tuple[dict, list[str]]:
    """T3-98: the search / calc sentences of #93 (graph/queries.py). Which of them the graph then used depends on
    AGENT_REWRITE, which the span does not carry: the next steps' input (input_question) shows it.

    T3-113: there is no calc sentence any more, and a sentence the check flags is used: the tool says search_flagged /
    parts_flagged. *_dropped keeps its meaning (the sentence was not used: "form", or "count" for parts, and every
    reason in records before T3-113); *_flagged is a reason for a sentence that was used anyway."""
    parts = out.get("search_parts") if isinstance(out.get("search_parts"), list) else []
    drop = lambda v: v if v in QUERY_DROPS else None  # noqa: E731 - a closed code list, never free text

    def split(name: str) -> tuple[str | None, str | None]:
        """(dropped, flagged) of one sentence from the new key or the old one."""
        if f"{name}_flagged" not in out:
            return drop(out.get(f"{name}_dropped")), None
        why = drop(out.get(f"{name}_flagged"))
        return (why, None) if why in QUERY_USED_NOT else (None, why)

    search_dropped, search_flagged = split("search")
    parts_dropped, parts_flagged = split("parts")
    detail = {**_pick(out, "by"), "had_previous": bool(args.get("previous_question")),
              "search_written": bool(out.get("search_query")), "calc_written": bool(out.get("calc_query")),
              "n_parts": len(parts), "search_dropped": search_dropped, "search_flagged": search_flagged,
              "calc_dropped": drop(out.get("calc_dropped")), "parts_dropped": parts_dropped,
              "parts_flagged": parts_flagged}
    texts = [f"{k}: {out[k]}" for k in ("search_query", "calc_query") if isinstance(out.get(k), str) and out[k]]
    texts += [f"search_part {i + 1}: {p}" for i, p in enumerate(parts) if isinstance(p, str)]
    if out.get("thought"):
        texts.append(f"thought: {out['thought']}")
    return detail, texts


def _retrieve(args: dict, out: dict) -> tuple[dict, list[str]]:
    return {**_pick(out, "prefetch", "deferred", "n_candidates"),
            "candidates": [str(k) for k in (out.get("candidates") or [])[:MAX_DETAIL_KEYS]]}, []


def _search(args: dict, out: dict) -> tuple[dict, list[str]]:
    rerank2 = [s for s in out.get("spans") or [] if isinstance(s, dict) and s.get("node") == "rerank2"]
    return {**_pick(out, "route", "refusal_reason"), "picked": _keys(out.get("picked")),
            "candidates": _scored(out.get("candidates")),
            "stage2_failed": any(bool(s.get("stage2_error")) for s in rerank2)}, []


def _stat(args: dict, out: dict) -> tuple[dict, list[str]]:
    refusal = out.get("refusal") if isinstance(out.get("refusal"), dict) else {}
    return {**_pick(args, "table_key", "period_start", "period_end", "regions", "dimensions", "table_keys"),
            **_pick(out, "outcome", "numbers_origin", "numbers_verified", "defaults_verified"),
            "refusal_reason": refusal.get("reason"),
            "default_applied": sorted((out.get("default_applied") or {}).keys()),
            "sources": [s.get("tbl_id") for s in out.get("sources") or [] if isinstance(s, dict)][:MAX_DETAIL_KEYS]}, []


def _chart(args: dict, out: dict) -> tuple[dict, list[str]]:
    return _pick(out, "table_key", "chart_type", "kind", "drawn"), []


def _combine(args: dict, out: dict) -> tuple[dict, list[str]]:
    return {**_pick(args, "op"), "n_answers": len(args.get("answers") or [])}, []


def _review(args: dict, out: dict) -> tuple[dict, list[str]]:
    checks = out.get("review") if isinstance(out.get("review"), dict) else {}
    return {**_pick(args, "numbers_verified", "chart_drawn", "chart_available"), **_pick(out, "ok"),
            "checks": {k: v for k, v in checks.items() if isinstance(v, bool) or v is None}}, []


def _plan(args: dict, out: dict) -> tuple[dict, list[str]]:
    """T3-102 table plan: the route, how many top candidates it read, and the split (moved here from classify)."""
    detail = {**_pick(out, "route", "by", "combine_op", "split_by"),
              "n_tables": len(args.get("tables") or []), "n_plan_keys": len(out.get("plan_keys") or []),
              "n_sub_questions": len(out.get("sub_questions") or [])}
    texts = [f"sub_question {i + 1}: {q}" for i, q in enumerate(out.get("sub_questions") or []) if isinstance(q, str)]
    texts += [f"plan: {out['thought']}"] if out.get("thought") else []
    return detail, texts

def _key_fact(args: dict, out: dict) -> tuple[dict, list[str]]:
    """12/3 QA key number: which cited fact the light judge picked (an id, no value) and how many it chose from."""
    answer = args.get("answer") if isinstance(args.get("answer"), dict) else {}
    cited = [p for p in answer.get("parts") or [] if isinstance(p, dict) and p.get("kind") == "fact"]
    texts = [f"key_fact: {out['thought']}"] if out.get("thought") else []
    return {**_pick(out, "fact_id", "by"), "n_cited": len(cited)}, texts


# tool name -> (arguments, result) -> (detail of allowed keys, reasoning texts). A tool not listed keeps the skeleton only.
# The names are the agent's tools (tests/test_log_schema.py checks they still exist). Question and answer text are never
# read: they are in request_logs already, and a copy here would escape nothing but the 90-day purge of that column.
# Exception (T3-98): a step called with a question that is not the turn's (a sub-question, a rewritten sentence) keeps
# that input, masked, in `text` (INPUT_TOOLS): it is not in request_logs, and without it a step's output has no input.
TOOL_DETAIL = {
    "classify_question": _classify, "rewrite_question": _rewrite, "retrieve_candidates": _retrieve,
    "search_tables": _search, "summarize_stat": _stat, "make_chart": _chart, "combine_values": _combine,
    "review_answer": _review, "rewrite_queries": _rewrite_queries, "plan_tables": _plan, "pick_key_fact": _key_fact,
}
INPUT_TOOLS = ("retrieve_candidates", "search_tables", "summarize_stat")
# T3-97: the output of each decision step (the agent's result of that step), masked, as one "@@output@@ {json}" line
# at the end of `text`. Allowed keys per tool, like TOOL_DETAIL: a result key the agent adds later is not stored until
# it is listed here. The answer-making steps (summarize_stat, combine_values, make_chart) are not listed: their results
# hold statistics and the answer. The question as typed is not copied (search `question`, classify `rewrite_source`).
_TABLE = ("key", "table_name", "survey_name", "period", "score")
OUTPUT_KEYS = {
    "classify_question": ("intent", "interpreted_by", "resolved_question", "reused_table", "carried_over",
                          "chart_requested", "chart_type", "chart_only", "template", "refusal_reason", "missing",
                          "sub_questions", "combine_op", "split_by", "relation", "trace"),
    "rewrite_question": ("question", "by", "thought", "sufficiency", "sufficiency_by", "sufficiency_thought", "missing"),
    "rewrite_queries": ("search_query", "calc_query", "search_parts", "search_dropped", "calc_dropped", "parts_dropped",
                        "search_flagged", "parts_flagged", "by", "thought"),
    "search_tables": ("route", "refusal_reason", "picked", "candidates"),
    "review_answer": ("review", "ok", "thought"),
    "plan_tables": ("route", "plan_keys", "sub_questions", "combine_op", "split_by", "by", "thought", "tables"),
    "pick_key_fact": ("fact_id", "by", "thought"),
}
# T3-120 R0 (STAT_CHECK_LOG=on, STAT_CHECK_FAIL): phase 1 step spans that keep why a computed answer was checked,
# replanned or refused. Only the T3-120 attributes are read (none of them is there with the switches off, so the rows
# are as before): the short ones go to `detail`, the ones that hold the question's words (a reason, a rewritten
# sentence, a plan) to `text`, masked, as a tool's reasoning (not with is_internal).
STEP_DETAIL = {
    "plan_check.result": ("check.final", "replan.route", "replan.adopted", "replan.why"),
    "analyze.llm_rewrite": ("rewrite.route", "rewrite.used", "rewrite.periods"),
    "analyze.llm_plan": ("plan.status", "plan.placed", "plan.computed"),
    "analyze.llm_plan_retry": ("plan.status", "plan.placed", "plan.computed"),
}
STEP_TEXTS = {
    "plan_check.result": ("check.match",),
    "analyze.plan_check": ("check.asked", "check.match"),
    "analyze.llm_rewrite": ("rewrite.text", "rewrite.lost"),
    "analyze.llm_plan": ("plan.body", "plan.problems"),
    "analyze.llm_plan_retry": ("plan.body", "plan.problems"),
}


def _step_detail(span) -> tuple[dict | None, list[str]]:
    """T3-120 R0: (detail, texts) of a phase 1 step span, from its T3-120 attributes only; (None, []) without them."""
    a = span.attributes or {}
    detail = {k: a[k] for k in STEP_DETAIL.get(span.name, ()) if a.get(k) is not None}
    texts = [f"{k}: {a[k]}" for k in STEP_TEXTS.get(span.name, ()) if a.get(k)]
    return (detail or None), texts


OUTPUT_ITEM_KEYS = {"picked": _TABLE, "candidates": _TABLE, "trace": ("step", "action", "by", "thought")}
OUTPUT_LINE = "@@output@@ "
OUTPUT_MAX = 6000  # characters of one output line; a longer one is replaced by {"omitted": true, "length": n}


def _masked(value):
    """Mask every string inside the value (not the JSON text: a long number such as a 16-digit score would be read as
    a card number and the JSON would break). Floats are rounded to 3 places like the detail scores."""
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, dict):
        return {k: _masked(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_masked(v) for v in value]
    return value


def _output(tool: str, result: dict) -> dict:
    """The allowed keys of one decision step's result; list items of picked / candidates / trace keep their own keys."""
    out = {}
    for k in OUTPUT_KEYS[tool]:
        if k not in result:
            continue
        v = result[k]
        if k in OUTPUT_ITEM_KEYS and isinstance(v, list):
            v = [{ik: i.get(ik) for ik in OUTPUT_ITEM_KEYS[k] if ik in i} if isinstance(i, dict) else i
                 for i in v[:MAX_DETAIL_KEYS]]
        out[k] = v
    return out


def _json(value) -> dict:
    if not value:
        return {}
    try:
        got = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _norm(text: str | None) -> str:
    return " ".join((text or "").split())


def span_rows(spans: Iterable, request_id: str, *, is_internal: bool = False, question: str | None = None) -> list[dict]:
    """The request_spans rows of one turn: every span of the trace in start order, the root first (seq 0).

    Tool spans get `detail` (TOOL_DETAIL) and, unless is_internal, the masked reasoning `text`. A detail reader that
    fails leaves that span with the skeleton only (a tool result shape the store does not know).
    question: the turn's masked question (request_logs.question). A step of INPUT_TOOLS called with another question
    gets `detail.input_differs` and that input first in `text` (T3-98). Side effects: none.
    """
    spans = list(spans)
    root = next((s for s in spans if s.name == ROOT_SPAN), None)
    if root is None:
        return []
    by_id = {s.context.span_id: s for s in spans if s.context.trace_id == root.context.trace_id}
    ordered = [root, *sorted((s for s in by_id.values() if s is not root), key=lambda s: s.start_time or 0)]
    seq_of = {s.context.span_id: i for i, s in enumerate(ordered)}
    t0 = root.start_time
    rows = []
    for seq, span in enumerate(ordered):
        a = span.attributes or {}
        kind = "turn" if span is root else _kind(span)
        row = {
            "request_id": request_id, "seq": seq,
            "parent_seq": seq_of.get(span.parent.span_id) if span.parent is not None else None,
            "name": span.name[:SPAN_NAME_MAX], "kind": kind,
            "stage": "agent" if span is root else _stage(span, by_id),
            "start_ms": round((span.start_time - t0) / 1e6) if span.start_time and t0 else None,
            "duration_ms": _ms(span),
            "status": "error" if span.status.status_code.name == "ERROR" else "ok",
            "error_type": str(a["error.type"])[:SPAN_ERROR_MAX] if a.get("error.type") else None,
            "model": str(a["gen_ai.request.model"])[:64] if a.get("gen_ai.request.model") else None,
            "input_tokens": a.get("gen_ai.usage.input_tokens"), "output_tokens": a.get("gen_ai.usage.output_tokens"),
            "detail": None, "text": None, "text_len": None,
        }
        reader = TOOL_DETAIL.get(_key(span)) if kind == "tool" else None
        if kind != "tool" and (span.name in STEP_DETAIL or span.name in STEP_TEXTS):  # T3-120 R0
            detail, texts = _step_detail(span)
            row["detail"] = detail
            if texts and not is_internal:
                full = mask("\n".join(texts))[:SPAN_TEXT_MAX]
                row["text"], row["text_len"] = full, len(full)
        if reader is not None:
            args = _json(a.get("gen_ai.tool.call.arguments"))
            try:
                detail, texts = reader(args, _json(a.get("gen_ai.tool.call.result")))
            except Exception:  # noqa: BLE001 - an unknown result shape keeps the skeleton
                detail, texts = None, []
            asked = args.get("question")
            if detail is not None and _key(span) in INPUT_TOOLS and isinstance(asked, str):
                differs = _norm(mask(asked)) != _norm(question) if question is not None else None
                detail = {**detail, "input_differs": differs}
                if differs:
                    texts = [f"input_question: {asked}", *texts]
            row["detail"] = detail
            output = None
            if _key(span) in OUTPUT_KEYS and detail is not None and not is_internal:
                result = _json(a.get("gen_ai.tool.call.result"))
                if result:
                    line = json.dumps(_masked(_output(_key(span), result)), ensure_ascii=False, default=str)
                    output = OUTPUT_LINE + (line if len(line) <= OUTPUT_MAX
                                            else json.dumps({"omitted": True, "length": len(line)}))
            if (texts or output) and not is_internal:
                masked = mask("\n".join(texts))[:SPAN_TEXT_MAX] if texts else ""
                full = "\n".join(x for x in (masked, output) if x)
                row["text"], row["text_len"] = full, len(full)
        rows.append(row)
    return rows
