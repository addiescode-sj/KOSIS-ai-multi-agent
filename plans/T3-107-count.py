"""T3-107: read-only count (no code changed). Tables whose periods go past now (2026-12), tables with years and
months together, and golden questions that say no period on such tables (with the gold periods).

Reads data/tables.jsonl one line at a time (periods list only) and the two golden files (small).

    .venv/Scripts/python.exe -X utf8 plans/T3-107-count.py > plans/T3-107-count.out
"""
import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOW_Y, NOW_M = "2026", "202612"
# a period said in the question: a year, a month, a relative or range word (rough, for counting only)
SAID = re.compile(r"\d{4}|올해|작년|지난해|재작년|내년|최근|년 전|월|분기|반기|년대|년간|부터|까지|추이|변화|증감|전년")
FUTURE_WORD = re.compile(r"전망|예상|장래|추계|향후|앞으로|미래")


def future(p: str) -> bool:
    return (len(p) == 4 and p > NOW_Y) or (len(p) == 6 and p > NOW_M)


tables = {}
with open(ROOT / "data/tables.jsonl", encoding="utf-8") as f:
    for line in f:
        r = json.loads(line)
        ps = [str(p) for p in r.get("periods") or []]
        years = [p for p in ps if len(p) == 4]
        months = [p for p in ps if len(p) == 6]
        tables[r["info"]["key"]] = {
            "future": [p for p in ps if future(p)],
            "mixed": bool(years and months),
            "last": max(ps) if ps else None,  # what string order picks as "latest"
            "last_year": max(years) if years else None,
            "cap_year": max([y for y in years if y <= NOW_Y], default=None),
        }
n = len(tables)
fut = [k for k, t in tables.items() if t["future"]]
mix = [k for k, t in tables.items() if t["mixed"]]
mix_month_last = [k for k in mix if len(tables[k]["last"]) == 6]
print(f"tables {n}")
print(f"periods past {NOW_Y}/{NOW_M}: {len(fut)} tables; last future year histogram "
      f"{collections.Counter(max(tables[k]['future']) [:4] for k in fut).most_common(12)}")
print(f"  of them with no year <= {NOW_Y}: {sum(1 for k in fut if tables[k]['cap_year'] is None and all(len(p)==4 for p in tables[k]['future']))}")
print(f"years and months together: {len(mix)} tables; string-order latest is a month: {len(mix_month_last)}")
print(f"both: {len(set(fut) & set(mix))}")

for name in ("calculation_golden.jsonl", "e2e_golden_calc.jsonl"):
    rows = [json.loads(x) for x in (ROOT / "evals/datasets" / name).read_text(encoding="utf-8").splitlines() if x.strip()]
    hit = []
    for c in rows:
        t = tables.get(c.get("table_key"))
        q = c.get("question") or ""
        if t is None or not (t["future"] or t["mixed"]):
            continue
        facts = (c.get("required_facts") or []) + (c.get("aux_facts") or [])
        gold = sorted({str(x["period"]) for x in facts if x.get("period")})
        hit.append((c["qid"], "said" if SAID.search(q) else "NONE", "future-word" if FUTURE_WORD.search(q) else "",
                    "F" if t["future"] else "", "M" if t["mixed"] else "", t["last"], t["cap_year"], gold, q[:60]))
    none = [h for h in hit if h[1] == "NONE"]
    print(f"\n{name}: {len(rows)} rows; on future/mixed tables {len(hit)}; saying no period {len(none)}")
    for h in hit:
        print("  ", h)
