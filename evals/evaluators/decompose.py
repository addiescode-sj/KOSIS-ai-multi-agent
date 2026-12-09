"""Decomposition grading (T3-124, plans/T3-124.md): a splitter's sub-questions against the hand-written gold.

- Parts are matched by position (splitters keep the original order). Matching by shared conditions would pair a
  contaminated part with the wrong gold part and hide the contamination (review 5). A different count fails the turn
  with no condition scores.
- Conditions of a predicted part: period and 시도 from the phase 2 parse, sex and scenario from the splitter's own
  regexes (ParsedQuery has no such fields). The gold side is never parsed (evals/builders/decompose.py).
- A wrong condition is "extra" (gold has none: a condition of another part was attached), "missing" (gold has one, the
  part lost it) or "wrong" (both set, different values).
- region_from (T5): the predicted depends_on (index of the part whose answer decides this part, T3-125) must match the
  gold region_from part by part; a splitter that gives none fails such a turn on "depends".
"""

from __future__ import annotations

from collections.abc import Callable

from kosis_agent.graph.multiquery import SCENARIO, SEX

from evals.schemas import DecomposeItem, DecomposeSub

FIELDS = ("measure", "period", "regions", "sex", "scenario")


def period_of(parsed) -> str | None:
    if len(parsed.years) > 1:
        return ",".join(str(y) for y in parsed.years)
    if parsed.period_start:
        return parsed.period_start if parsed.period_start == parsed.period_end else f"{parsed.period_start}-{parsed.period_end}"
    return "recent" if parsed.recent else None


def sex_of(text: str) -> str | None:
    found = sorted({"남" if w.startswith("남") else "여" for w in SEX.findall(text)})
    return "".join(found) or None


def scenario_of(text: str) -> str | None:
    words = SCENARIO.findall(text)
    return next((w for w in words if w in ("중위", "고위", "저위")), "proj" if words else None)


def read(text: str, parse: Callable) -> dict:
    parsed = parse(text)
    return {"period": period_of(parsed), "regions": sorted(parsed.regions), "sex": sex_of(text), "scenario": scenario_of(text)}


def _squash(text: str) -> str:
    return "".join(text.split())


def kind_of(want, got) -> str:
    if not want:
        return "extra"
    return "missing" if not got else "wrong"


def grade_sub(gold: DecomposeSub, text: str, parse: Callable) -> dict[str, str]:
    """{field: error kind} for the wrong fields of one part ({} = right)."""
    errors = {}
    if _squash(gold.measure) not in _squash(text):
        errors["measure"] = "missing"
    if gold.out_of_scope:
        return errors
    got = read(text, parse)
    want = {"period": gold.period, "regions": sorted(gold.regions), "sex": gold.sex, "scenario": gold.scenario}
    for field, value in want.items():
        if field == "regions" and gold.region_from is not None:
            continue
        if value != got[field]:
            errors[field] = kind_of(value, got[field])
    return errors


def grade(item: DecomposeItem, subs: list[str], op: str | None, parse: Callable,
          depends: list[int | None] | None = None) -> dict:
    """One turn: predicted sub-questions ([] or one = not split), op and depends_on against the gold."""
    pred = subs if len(subs) > 1 else []
    want_split = len(item.subs) > 1
    got_depends = [*(depends or [])[:len(pred)], *[None] * (len(pred) - len(depends or []))]
    want_depends = [s.region_from for s in item.subs] if want_split else []
    row = {"count_ok": len(pred) == (len(item.subs) if want_split else 0), "op_ok": (op or None) == item.op,
           "sub_errors": [], "depends_ok": got_depends == want_depends if len(pred) == len(want_depends) else
           not any(d is not None for d in want_depends)}
    if row["count_ok"] and want_split:
        row["sub_errors"] = [grade_sub(g, text, parse) for g, text in zip(item.subs, pred)]
    row["conditions_ok"] = row["count_ok"] and not any(row["sub_errors"])
    row["passed"] = row["conditions_ok"] and row["op_ok"] and row["depends_ok"]
    return row


def summarize(rows: list[dict]) -> dict:
    """Overall and per type: pass, count right, conditions right (given the count), and error kinds per field."""
    def block(rs: list[dict]) -> dict:
        counted = [r for r in rs if r["count_ok"]]
        kinds: dict[str, int] = {}
        for r in rs:
            for errs in r["sub_errors"]:
                for field, kind in errs.items():
                    kinds[f"{field}:{kind}"] = kinds.get(f"{field}:{kind}", 0) + 1
        return {"n": len(rs), "passed": sum(r["passed"] for r in rs), "count_ok": len(counted),
                "conditions_ok": sum(r["conditions_ok"] for r in rs), "op_ok": sum(r["op_ok"] for r in rs),
                "errors": dict(sorted(kinds.items()))}

    types = sorted({r["type"] for r in rows}, key=lambda t: int(t.split("_")[0][1:]))
    return {**block(rows), "by_type": {t: block([r for r in rows if r["type"] == t]) for t in types}}
