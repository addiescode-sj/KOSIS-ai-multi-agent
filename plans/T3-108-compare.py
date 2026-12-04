"""T3-108 split vs joint: relation accuracy, turn pass, and the understand step's own cost, from two agent runs.

    uv run python -X utf8 plans/T3-108-compare.py evals/reports/<split run> evals/reports/<joint run>

Reads each run's results.jsonl (rows of evals/evaluators/agent: sid, turn, passed, gold_relation, classify_relation,
classify_llm_calls, classify_ms). Kinds come from the sid (T108-N-001 -> N, MT-E-001 -> E). Also lists the turns that
passed in split and failed in joint (the adoption rule: correct -> wrong = 0).
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path


def rows(folder: Path) -> dict[tuple, dict]:
    out = {}
    for line in (folder / "results.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            out[(r["sid"], r.get("run", 0), r.get("turn", 0))] = r
    return out


def kind(sid: str) -> str:
    parts = sid.split("-")
    return parts[1] if len(parts) > 2 else sid


def pct(values: list[float], q: float) -> float:
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))] if values else 0.0


def summary(name: str, data: dict[tuple, dict]) -> None:
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for (sid, _, _), r in data.items():
        by_kind[kind(sid)].append(r)
    print(f"\n== {name} ({len(data)} turns)")
    print("kind | turns | turn pass | relation acc (n) | classify LLM calls/turn | classify ms p50 / p95")
    for k, rs in sorted(by_kind.items()):
        graded = [r for r in rs if r.get("gold_relation")]
        acc = sum(r.get("classify_relation") == r["gold_relation"] for r in graded)
        calls = [r.get("classify_llm_calls") or 0 for r in rs]
        ms = [r.get("classify_ms") or 0.0 for r in rs]
        print(f"{k} | {len(rs)} | {sum(r['passed'] for r in rs) / len(rs):.3f} | "
              f"{(acc / len(graded)) if graded else float('nan'):.3f} ({len(graded)}) | "
              f"{statistics.mean(calls):.2f} | {pct(ms, .5):.0f} / {pct(ms, .95):.0f}")
    wrong = Counter(f"{r['gold_relation']} -> {r.get('classify_relation')}" for r in data.values()
                    if r.get("gold_relation") and r.get("classify_relation") != r["gold_relation"])
    print("relation confusion:", dict(wrong) or "none")


def main() -> None:
    base, after = Path(sys.argv[1]), Path(sys.argv[2])
    a, b = rows(base), rows(after)
    summary(f"split {base.name}", a)
    summary(f"joint {after.name}", b)
    common = sorted(set(a) & set(b))
    lost = [k for k in common if a[k]["passed"] and not b[k]["passed"]]
    won = [k for k in common if not a[k]["passed"] and b[k]["passed"]]
    print(f"\npaired turns {len(common)} · correct->wrong {len(lost)} · wrong->correct {len(won)}")
    for k in lost:
        print("  LOST", k, b[k].get("errors"), "relation", a[k].get("classify_relation"), "->", b[k].get("classify_relation"))
    for k in won:
        print("  WON ", k, "relation", a[k].get("classify_relation"), "->", b[k].get("classify_relation"))


if __name__ == "__main__":
    main()
