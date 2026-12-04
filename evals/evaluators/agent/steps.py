"""Pipeline step tools of a turn (T3-70): what each step decided and which calls were wasted. Never an error.

The step tools (tools.STEP_TOOLS) are optional: calling one is never extra_call (tools.py). They are read here instead:
- step_record: per turn, calls per step tool, retrieve_candidates calls no search_tables call used (a prefetch the turn
  threw away, or a search for a question the turn then rewrote), and the classify_question decision.
- step_labels: the turn's classification labels (reading, sub_questions, op) read from the classify_question result,
  so label grading reads the tool record, not one graph's state fields (T3-10 compares architectures on it).
"""

from __future__ import annotations

from collections import Counter

from evals.evaluators.agent.tools import STEP_TOOLS
from evals.evaluators.labels import reading_of
from evals.schemas import TurnLabels


def _result(call: dict) -> dict:
    result = call.get("result")
    return result if isinstance(result, dict) else {}


def classify_result(calls: list[dict]) -> dict | None:
    """The turn's (last) classify_question result, or None when the turn has none (a run before T3-70)."""
    return next((_result(c) for c in reversed(calls) if c.get("name") == "classify_question"), None)


def plan_result(calls: list[dict]) -> dict | None:
    """The turn's (last) plan_tables result (T3-102), or None."""
    return next((_result(c) for c in reversed(calls) if c.get("name") == "plan_tables"), None)


def wasted_candidates(calls: list[dict]) -> int:
    """retrieve_candidates calls whose question no search_tables call of the turn picked from."""
    searched = {(c.get("args") or {}).get("question") for c in calls if c.get("name") == "search_tables"}
    return sum((c.get("args") or {}).get("question") not in searched for c in calls if c.get("name") == "retrieve_candidates")


def step_record(calls: list[dict]) -> dict:
    counts = Counter(c["name"] for c in calls if c.get("name") in STEP_TOOLS)
    decided = classify_result(calls)
    return {"step_calls": dict(counts), "wasted_candidates": wasted_candidates(calls),
            "classify_intent": decided.get("intent") if decided else None,
            "classify_relation": decided.get("relation") if decided else None,  # T3-108
            "plan_route": (plan_result(calls) or {}).get("route")}


def step_labels(labels: TurnLabels | None, calls: list[dict], question: str, had_table: bool) -> TurnLabels | None:
    """labels with reading / sub_questions / op taken from the classify_question result (the decision as the step
    made it); the rest (outcome, refusal, formula ...) stays from the turn's end. Unchanged without that result."""
    decided = classify_result(calls)
    if labels is None or decided is None:
        return labels
    reading = reading_of(had_table=had_table, use_previous_table=bool(decided.get("reused_table")),
                         chart_only=bool(decided.get("chart_only")),
                         resolved=decided.get("resolved_question") or question, question=question,
                         by=decided.get("interpreted_by") or "none")
    planned = plan_result(calls) or decided  # T3-102: the split is on plan_tables (older runs: on classify_question)
    relation = decided.get("relation")  # T3-108 (runs before it have none: the state's value stays)
    return labels.model_copy(update={"reading": reading, "sub_questions": list(planned.get("sub_questions") or []),
                                     "op": planned.get("combine_op"),
                                     **({"relation": relation} if relation in ("new", "follow_up", "chart_only") else {})})
