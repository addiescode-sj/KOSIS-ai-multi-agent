"""T3-108 scenarios: does the understand step tell a follow-up from a new question in the middle of a conversation.
Data only, no LLM, no Parquet read.

    python -m evals.builders.topic_turns     # writes OUT (below) into evals/datasets/

Kinds (plans/T3-108.md "5. 측정", review 2 points 5 and 6):

    N  new mid-conversation  turn 1 = a golden question, turn 2 = a golden calculation question about other tables,
                             verbatim -> new search, no carry-over; numbers graded (calc_qid), relation "new"
    T  three-turn chain      turn 1 = a one-fact value question, turn 2 = "{region}은?", turn 3 = "{year-1}년은?"
                             -> same table both times; structure only (no numbers), relation "follow_up"
    F  no-measure follow-up  turn 2 = "그럼 남자만" / "비율로는?" ... after a golden question -> phase 1 on the same table
                             (or one of its gold slot); structure only, relation "follow_up". Whether the table holds
                             the asked split is not checked (no Parquet read): the relation label is the measure, the
                             turn pass is reported apart

Every turn carries labels.relation (turn 1: "new"). The runner grades it against the classify_question result
(evaluators.agent.steps, row gold_relation / classify_relation). Numbers are graded only on N (golden items).
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from kosis_rag.shared.vocab import SIDO

from evals.builders.multiturn import (CALC, SHORT, add_alternates, alternates, eun, first_turn, l1_items, region_of,
                                      stat_call)
from evals.schemas import DATASETS, AgentScenario, CalcItem, RetrievalItem

ROOT = Path(__file__).resolve().parents[2]
OUT = DATASETS / "agent_scenarios_t3108.jsonl"
N_CAP, T_CAP, F_CAP = 24, 15, 15
NO_MEASURE = ["그럼 남자만", "여자는?", "그럼 비율로는?", "전년 대비 증감은?", "남녀로 나눠서 보여줘"]


def labelled(turn: dict, relation: str) -> dict:
    turn["expect"]["labels"] = {"relation": relation}
    return turn


def l1_turn(item: RetrievalItem, calc_ids: set[str], tools: list[dict] | None = None) -> dict:
    """A turn on a retrieval golden question: ends on any table of its L1 gold slot; numbers where it is a calc item."""
    gold = item.gold_keys
    primary = next(iter(item.primary_keys & gold), None) or sorted(gold)[0]
    e = {"tools": tools or [{"name": "search_tables"}, stat_call(primary)], "table_key": primary,
         "alt_table_keys": sorted(gold - {primary})}
    if item.phase1_id in calc_ids:
        e["calc_qid"] = item.phase1_id
    return {"question": item.question, "expect": e}


def build(calc_path: Path = CALC, seed: int = 0) -> list[AgentScenario]:
    rng = random.Random(seed)
    alt = alternates()
    items = [CalcItem.model_validate_json(line) for line in calc_path.read_text(encoding="utf-8").splitlines()
             if line.strip()]
    answerable = [i for i in items if i.kind == "answerable"]
    calc_ids = {i.qid for i in answerable}
    scenarios: list[dict] = []

    def add(kind: str, turns: list[dict]) -> None:
        n = sum(s["notes"] == kind for s in scenarios) + 1
        scenarios.append(add_alternates({"sid": f"T108-{kind}-{n:03d}", "split": "dev", "source": "synthetic",
                                         "notes": kind, "turns": turns}, alt, {}))

    l1 = l1_items()
    # N: a golden calculation question (numbers graded) asked after a question about other tables. Turn 2 comes from
    # the calculation golden set itself (first_turn: its table, its alternates by calc_qid), not only the few retrieval
    # items that are also calculation items (10 on 2026-12-04, too few for the >= 20 the plan asks)
    seconds = [i for i in answerable if i.table_key]
    rng.shuffle(seconds)
    used = 0
    for b in seconds:
        tables = {b.table_key} | alt.get(b.qid, set())
        firsts = [a for a in l1 if not a.gold_keys & tables]
        if not firsts:
            continue
        a = rng.choice(firsts)
        add("N", [labelled(l1_turn(a, calc_ids), "new"), labelled(first_turn(b), "new")])
        used += 1
        if used == N_CAP:
            break

    # T: region then year on a one-fact value question (same table, structure only)
    values = [i for i in answerable if i.type == "value" and len(i.required_facts) == 1]
    rng.shuffle(values)
    for item in values:
        fact = item.required_facts[0]
        region, year = region_of(fact), (fact.period or "")[:4]
        if region is None or not year.isdigit():
            continue
        target = rng.choice([r for r in SIDO if r != region[1]])
        short, before = SHORT[target], str(int(year) - 1)
        first = labelled(first_turn(item), "new")
        first["expect"]["calc_qid"] = None  # structure only: the chain's later numbers are not built here
        first["expect"]["origin"] = item.qid  # its gold slot's other tables (add_alternates)
        same = {"tools": [stat_call(item.table_key)], "table_key": item.table_key, "origin": item.qid}
        add("T", [first,
                  labelled({"question": f"{short}{eun(short)}?", "expect": dict(same)}, "follow_up"),
                  labelled({"question": f"{before}년{eun(before + '년')}?", "expect": dict(same)}, "follow_up")])
        if sum(s["notes"] == "T" for s in scenarios) == T_CAP:
            break

    # F: a follow-up with no measure (the case understand used to send to clarify)
    pool = l1[:]
    rng.shuffle(pool)
    for item in pool[:F_CAP]:
        first = labelled(l1_turn(item, calc_ids), "new")
        key = first["expect"]["table_key"]
        second = {"question": rng.choice(NO_MEASURE), "expect": {
            "tools": [stat_call(key)], "table_key": key, "alt_table_keys": first["expect"]["alt_table_keys"]}}
        add("F", [first, labelled(second, "follow_up")])

    for s in scenarios:  # the origin key only feeds add_alternates
        for t in s["turns"]:
            t["expect"].pop("origin", None)
    return [AgentScenario.model_validate(s) for s in scenarios]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--calc", type=Path, default=CALC)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    scenarios = build(args.calc, args.seed)
    OUT.write_text("".join(s.model_dump_json(exclude_none=True) + "\n" for s in scenarios), encoding="utf-8")
    counts: dict[str, int] = defaultdict(int)
    for s in scenarios:
        counts[s.notes] += 1
    print(json.dumps(dict(counts)), f"{len(scenarios)} scenarios -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
