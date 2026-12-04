"""Tool calls of a turn: which tools ran, in which order, with which arguments (alternate-table attempts set aside).

T3-70: tools come in three kinds (user rule, plans/T3-70.md):
- required: the golden expect.tools. A missing one is missing_call.
- optional (OPTIONAL_TOOLS): pipeline steps that gather or judge and put nothing in front of the user: the step tools
  (classify_question, rewrite_question, retrieve_candidates, review_answer) and search_tables. Calling one the golden
  does not list is never extra_call. Step tools are set aside before every other grader (STEP_TOOLS) and graded on
  their own in steps.py (decisions vs gold labels, wasted calls).
- output tools: everything else (summarize_stat: numbers and the answer sentence, make_chart, combine_values). Calling
  one the golden does not expect, or more often than it expects, is extra_call: e.g. computing an answer for a
  question no table can answer, or drawing a chart on a turn that must refuse.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from evals.evaluators.query import field_correct
from evals.schemas import TurnExpect


def _norm(value: Any) -> Any:
    if value is None:
        return None
    return [str(v) for v in value] if isinstance(value, (list, tuple, set)) else str(value)


STEP_TOOLS = frozenset({"classify_question", "rewrite_question", "retrieve_candidates", "review_answer",
                        "rewrite_queries", "plan_tables", "pick_key_fact"})
# rewrite_queries: T3-72 · plan_tables: T3-102 · pick_key_fact: 12/3 핵심 수치(화면에만 쓰임, 숫자를 만들지 않음)
OPTIONAL_TOOLS = STEP_TOOLS | {"search_tables"}


def action_calls(calls: list[dict]) -> list[dict]:
    """The calls every grader but steps.py reads: step tool calls set aside (T3-70)."""
    return [c for c in calls if c.get("name") not in STEP_TOOLS]


def _gave_up(call: dict) -> bool:
    """A summarize_stat call that did not answer from its table: refused, or the tool failed."""
    result = call.get("result")
    return call.get("status") == "error" or (isinstance(result, dict) and result.get("outcome") == "refused")


def final_calls(calls: list[dict]) -> list[dict]:
    """The calls a turn is graded on (T3-23): an alternate-table attempt is not a call of its own.

    A summarize_stat that refused (or failed) and is followed right away by a summarize_stat on another table_key is
    an attempt the agent moved on from; the later call stands for it (A refused -> B refused -> C answered leaves C).
    So a turn that answers from an alternate table is graded only on its final table and answer: lost_state when that
    table is not the expected one, wrong_numbers when the answer is wrong, never extra_call / false_refusal for the
    attempts. A repeated summarize_stat on the same table(s) is not an attempt and still counts as a call; a multi-table
    try (table_keys) and a one-table call on its first table are different tables (T3-102).
    Step tool calls are dropped first (action_calls, T3-70)."""
    out: list[dict] = []
    for call in action_calls(calls):
        prev = out[-1] if out else None
        if (prev is not None and prev["name"] == call["name"] == "summarize_stat" and _gave_up(prev)
                and _tables(prev) != _tables(call)):
            out[-1] = call
        else:
            out.append(call)
    return out



def _tables(call: dict) -> tuple:
    """The tables a summarize_stat call read: (table_key, table_keys). A refused multi-table try (table_keys, T3-61)
    followed by the same first table alone is another attempt, not a repeat (T3-102)."""
    args = call.get("args") or {}
    return args.get("table_key"), tuple(args.get("table_keys") or ())


def _subsequence(want: list[str], got: list[str]) -> bool:
    it = iter(got)
    return all(name in it for name in want)



def grade_tools(expect: TurnExpect, calls: list[dict]) -> tuple[dict, list[str]]:
    """Missing required calls, extra output calls (T3-70: optional tools never count as extra), the expected names as
    an in-order subsequence, and each graded argument field vs the same tool's k-th call with the L2 slot rule
    (table_key also accepts expect.alt_table_keys). tools_ok = no missing, no extra, in order."""
    want, got = [c.name for c in expect.tools], [c["name"] for c in calls]
    missing = Counter(want) - Counter(got)
    extra = Counter({name: n for name, n in (Counter(got) - Counter(want)).items() if name not in OPTIONAL_TOOLS})
    seen: Counter = Counter()
    args = []
    for call in expect.tools:
        same = [c for c in calls if c["name"] == call.name]
        pred = same[seen[call.name]] if seen[call.name] < len(same) else None
        seen[call.name] += 1
        for field, gold in call.args.items():
            value = _norm((pred.get("args") or {}).get(field)) if pred else None
            ok = pred is not None and (field_correct(field, gold, value)
                                       or (field == "table_key" and value in expect.alt_table_keys))
            args.append({"tool": call.name, "field": field, "ok": ok})
    order_ok = _subsequence(want, got)
    errors = []
    if missing:
        errors.append("missing_call")
    if extra:
        errors.append("extra_call")
    if not missing and not extra and not order_ok:
        errors.append("wrong_order")
    if any(not a["ok"] for a in args):
        errors.append("wrong_args")
    return {"tools_ok": not missing and not extra and order_ok, "order_ok": order_ok, "missing": dict(missing),
            "extra": dict(extra), "args": args}, errors
