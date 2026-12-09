"""T3-124 decompose layer: how a splitter cuts the decomposition golden set, graded per situation type. No search.

    python -m evals.run_eval --layer decompose --splitter rules --stage <name>    # split_by_rules, no LLM
    python -m evals.run_eval --layer decompose --splitter llm --stage <name>      # split_question (27B on deferred turns)
    python -m evals.run_eval --layer decompose --splitter llm-direct --stage <name>   # the 27B splitter on every turn
    python -m evals.run_eval --layer decompose --splitter graph --stage <name>    # the whole graph (27B understand·plan)
    ... --items DC-T5,DC-T9-02    # only these item ids (prefix match): a quick loop while changing the splitter

llm-direct sends every turn to the LLM splitter (make_llm_splitter) and keeps its split only when verify_split passes
(by = llm, else llm-rejected / llm-error and the turn counts as not split). It shows what the 27B splitter does on its
own, apart from the rules that decide today which turns reach it (3 of 48 in the first baseline).

rules and llm see one question, so the multi-turn types (T7·T8) are graded only by the graph. The graph runs with a
lookup search that maps each measure word to its table (evals/builders/decompose.py) and phase 1 mocked
(STAT_PROVIDER=mock unless set): a right split reaches the multi node with one table per part, and what is graded is
the graph state's sub_questions after the turn (the multi node folds parts that found one table back into one
question). Answers and refusals are not graded here.
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager

from evals.evaluators import decompose as dec
from evals.schemas import DECOMPOSE_GOLDEN, load_decompose
from evals.tasks.rules import parser

# measure word -> table, longest first in the lookup (evals/builders/decompose.py)
MEASURE_TABLES = {"출생아": "101_DT_1B8000H", "사망자": "101_DT_1B8000H", "외국인주민": "110_TX_11025_A000_A",
                  "1인 가구": "101_DT_1JC1502", "인구밀도": "101_DT_1B08024", "총인구": "101_DT_1BPA002"}


@contextmanager
def measure_lookup():
    """multiturn_dev.build with the measure-word lookup instead of the golden-question lookup (build(known=...) would
    also turn the split off, which is what is measured here)."""
    from evals.runners import multiturn_dev as mt

    original = mt.GoldenLookupSearch
    mt.GoldenLookupSearch = lambda known=None: original(known=MEASURE_TABLES)
    try:
        yield mt
    finally:
        mt.GoldenLookupSearch = original


def split_fn(name: str, parse):
    """question -> (sub_questions, op, by, depends_on) for the one-question splitters."""
    from kosis_agent.graph.multiquery import split_by_rules, split_question

    if name == "rules":
        return lambda q: (lambda s: (s.sub_questions, s.op, s.by, []))(split_by_rules(q, parse))
    from backend.app.config import agent_config, splitter_llm

    reader = splitter_llm(agent_config())
    if reader is None:
        raise SystemExit(f"--splitter {name}: no splitter model (STAGE2 server not set)")
    if name == "llm":
        return lambda q: (lambda s: (s.sub_questions, s.op, s.by, []))(split_question(q, parse, reader))

    from kosis_agent.graph.multiquery import structure

    def direct(q: str):
        try:
            got = reader(q)
        except Exception as exc:  # noqa: BLE001 - a reply that is not JSON = not split
            return [q], None, f"llm-error: {type(exc).__name__}", []
        subs = [s.strip() for s in got.sub_questions if s.strip()]
        if len(subs) < 2:
            return [q], None, "llm", []
        done = structure(got, q, parse)
        if done is None:
            return [q], None, "llm-rejected: " + " / ".join(subs), []
        return done[0], done[1], "llm", done[2]
    return direct


def graph_rows(items, parse) -> list[dict]:
    os.environ.setdefault("STAT_PROVIDER", "mock")
    with measure_lookup() as mt:
        graph = mt.build()
    rows = []
    for item in items:
        thread = f"{item.id}#decompose"
        started = time.perf_counter()
        state: dict = {}
        error = None
        try:
            for question in item.turns:
                state = graph.invoke({"messages": [("user", question)]}, config={"configurable": {"thread_id": thread}})
        except Exception as exc:  # noqa: BLE001 - one turn's error is that turn's failure
            error = f"{type(exc).__name__}: {exc}"
        subs = list(state.get("sub_questions") or [])
        rows.append(row_of(item, subs, state.get("combine_op"), parse, by=state.get("split_by"), route=state.get("route"),
                           ms=(time.perf_counter() - started) * 1000, error=error))
    return rows


def row_of(item, subs, op, parse, *, by=None, route=None, ms=0.0, error=None, depends=None) -> dict:
    graded = dec.grade(item, subs, op, parse, depends)
    return {"sid": item.id, "turn": len(item.turns) - 1, "type": item.type, "question": item.question,
            "pred_subs": subs, "pred_op": op, "pred_depends": depends or [], "by": by, "route": route, "error": error, "latency_ms": ms,
            "gold_subs": [s.model_dump(exclude_defaults=True) for s in item.subs], "gold_op": item.op, **graded}


def run(args) -> tuple[list[dict], dict, str]:
    items = load_decompose(DECOMPOSE_GOLDEN)
    if args.items:
        items = [i for i in items if i.id.startswith(tuple(p.strip() for p in args.items.split(",")))]
    parse = parser()
    if args.splitter == "graph":
        rows = graph_rows(items, parse)
    else:
        split = split_fn(args.splitter, parse)
        rows = []
        for item in items:
            if item.multi_turn:
                continue
            started = time.perf_counter()
            subs, op, by, depends = split(item.question)
            rows.append(row_of(item, subs, op, parse, by=by, depends=depends, ms=(time.perf_counter() - started) * 1000))
    summary = dec.summarize(rows)
    summary["splitter"] = args.splitter
    wrong = [r for r in rows if not r["passed"]]
    lines = [
        f"# Decompose (분해 골든셋, 오프라인) — {args.stage}", "",
        f"- 분해기 `{args.splitter}` · 골든 `{DECOMPOSE_GOLDEN.name}` · 턴 {len(rows)}"
        + (" (멀티턴 T7·T8은 graph에서만)" if args.splitter != "graph" else ""),
        "- 통과 = 하위 질문 개수 · 하위 질문마다 지표 낱말과 조건(기간·시도·성별·추계) · 계산(op) · 앞 결과 의존(T5)이 모두 맞음."
        " 하위 질문은 원문 순서대로 짝짓는다. 조건 오류: extra = 정답에 없는 조건이 붙음(남의 조건), missing = 자기 조건이 빠짐, wrong = 다른 값",
        f"- 전체 통과 **{summary['passed']}/{summary['n']}** · 개수 맞음 {summary['count_ok']} · 조건까지 맞음 {summary['conditions_ok']} · op 맞음 {summary['op_ok']}", "",
        "| 유형 | 턴 | 통과 | 개수 맞음 | 조건까지 맞음 | op 맞음 | 조건 오류 |", "| --- | --- | --- | --- | --- | --- | --- |",
        *[f"| {t} | {b['n']} | {b['passed']} | {b['count_ok']} | {b['conditions_ok']} | {b['op_ok']} | "
          + (", ".join(f"{k} {v}" for k, v in b["errors"].items()) or "-") + " |" for t, b in summary["by_type"].items()],
        "", f"## 틀린 턴 ({len(wrong)})", "", "| 문항 | 질문 | 예측 하위 질문 | 오류 |", "| --- | --- | --- | --- |",
        *[f"| {r['sid']} | {r['question'][:50]} | {' / '.join(r['pred_subs']) or '(나누지 않음)'}"
          + (f" · op {r['pred_op']}" if r["pred_op"] else "") + " | "
          + ("; ".join(filter(None, [
              r["error"] or "",
              r["by"] if str(r["by"] or "").startswith(("llm-rejected", "llm-error")) else "",
              "" if r["count_ok"] else f"개수 {max(len(r['pred_subs']), 1)}≠{len(r['gold_subs'])}",
              "" if r["op_ok"] else f"op {r['pred_op']}≠{r['gold_op']}",
              "" if r["depends_ok"] else "의존(T5) 표시 없음",
              *[f"#{i + 1} " + ",".join(f"{f}:{k}" for f, k in e.items()) for i, e in enumerate(r["sub_errors"]) if e]])))
          + " |" for r in wrong],
    ]
    return rows, summary, "\n".join(lines) + "\n"


def target(args, op: dict) -> str:
    return f"decompose-{args.splitter}"
