"""Run one evaluation layer and save results.jsonl, manifest.json and report.md under evals/reports/<stamp>-<stage>/.

    python -m evals.run_eval --layer l1 --retriever bm25-catalog --stage T2-04-bm25 [--split test] [--k 10]
    python -m evals.run_eval --layer l1 --retriever oracle --stage selfcheck          # Hit@1 must be 100%
    python -m evals.run_eval --layer l3 --stage T1-27-regrade --from-run <run folder>  # re-grade, no model call
    python -m evals.run_eval --layer l3 --stage p2-l3 --interval 5                     # calls HCX per question
    python -m evals.run_eval --layer l3 --stage T2-31 --calc-golden evals/datasets/calculation_golden.jsonl evals/datasets/calculation_golden_diverse.jsonl
    python -m evals.run_eval --layer e2e --retriever bm25-record --stage p2-e2e --interval 5   # search top 1 -> L3
    python -m evals.run_eval --layer l0 --stage T2-28-l0                               # metadata fill rates, no search
    python -m evals.run_eval --layer l2 --stage T2-28-l2 --split dev                   # parse_query vs query_golden
    python -m evals.run_eval --layer ablation --stage T2-28-slots --split dev --slot-source pred [--retriever dense]
    python -m evals.run_eval --layer l012 --stage T2-28-l012                           # L0 + L1 filter (gold, pred) + L2, dev
    python -m evals.run_eval --layer agent --stage T3-06-oracle --oracle --split all   # agent metrics self-check (1.000)
    python -m evals.run_eval --layer agent --stage T3-07-react --agent <module:function> --repeat 3   # live, pass^3
    python -m evals.run_eval --layer ragas --stage T3-19-ragas --from-run <e2e run folder>          # Ragas judge (T3-19)

L1 runs every item and grades the split shown: overall accuracy, Hit@k and the search's own refusals (no tau).
Every run writes results.jsonl, manifest.json, ops.json (latency, tokens, cost, tool failure rate), report.md and
report.html (charts, evals.report_html), and appends one aggregate line to evals/reports/ops_history.jsonl.
Run folders hold question text and table keys and stay out of git; ops_history holds aggregates only.
"""


from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import subprocess
from collections import Counter
from pathlib import Path

from kosis_agent.observability.tracing import SERVICE

from evals import ops, quality, report_html, trace
from evals.evaluators import alternates
from evals.schemas import AGENT_SCENARIOS, DATASETS, GOLDEN, QUERY_GOLDEN, ROOT, TABLES
from evals.tasks import ablation, agent, common, decompose, l0_metadata, l1_retrieval, l2_query, l3_calculation, l4_e2e, l012, online, ragas, rules

# T3-29: one module per evaluation task, each with run(args) -> (rows, summary, report) and, where it has them,
# owners(rows, summary) for the "고칠 담당" section and target(args, op) for its ops_history line.
TASKS = {"l0": l0_metadata, "l1": l1_retrieval, "l2": l2_query, "ablation": ablation, "l012": l012, "l3": l3_calculation,
         "e2e": l4_e2e, "agent": agent, "ragas": ragas, "online": online, "rules": rules, "decompose": decompose}
DEGRADED_EXIT = 3  # online: a drop against the earlier online records (T3-43); dev.sh passes it on
REPORTS = ROOT / "evals" / "reports"
CALC_GOLDEN = DATASETS / "calculation_golden.jsonl"
# T3-46: e2e runs the e2e golden scenarios (failure types + gold labels, evals/builders/e2e_golden.py) unless
# --calc-golden names a calculation file (the old one-question path, which ragas and the regression gate read)
E2E_SCENARIOS = DATASETS / "e2e_golden.jsonl"
E2E_CALC = DATASETS / "e2e_golden_calc.jsonl"
POOL = DATASETS / "retrieval_pool.csv"
# T3-23: search settings as arguments (argument > shell > .env > default). Each sets the variable evals/config.py reads.
SEARCH_ARGS = {
    "database_url": ("DATABASE_URL", "PostgreSQL + pgvector (default the compose postgres on localhost)"),
    "collection": ("VECTOR_COLLECTION", "dense collection, e.g. kosis_a_bgeft_202611032104"),
    "embed_ckpt": ("EMBED_CKPT", "query embedder checkpoint .pt, or base (untrained bge-m3)"),
    "rerank_ckpt": ("RERANK_CKPT", "stage 1 re-ranker .pt, or base (untrained bge-reranker-v2-m3); presets without stage 1 ignore it"),
    "text_format": ("TEXT_FORMAT", "table text format the collection must hold (n2-L60)"),
    "rerank_mode": ("RERANK_MODE", "stage 1: blend | score"),
    "answer_k": ("ANSWER_K", "candidates handed to gate"),
    "hq_build": ("HQ_BUILD", "question index build id (T2-39)"),
    "bm25_weight": ("BM25_WEIGHT", "RRF weight of the BM25 list (default 1 = phase 2 / service; 0 = dense order only)"),
    "stage2_prompt": ("STAGE2_PROMPT", "stage 2 prompt: v4 | v4m (multi-table together verdict, T3-61) | "
                      "v5m (short cards, T2-48) | v6m (default, code counts the conditions, T3-81)"),
    "hcx_thinking": ("HCX_THINKING", "stage 2 hcx: none | low"),
}


def apply_settings(args) -> Path | None:
    """Load .env (unless --no-env-file), then put the given search arguments into os.environ over it and the shell.
    Returns the .env file loaded, or None."""
    from kosis_agent.envfile import load_env_file

    loaded = None if args.no_env_file else load_env_file(args.env_file)
    for field, (name, _) in SEARCH_ARGS.items():
        if (value := getattr(args, field)) is not None:
            os.environ[name] = str(value)
    return loaded


def stage2_record(env) -> dict | None:
    """The stage 2 re-ranker as it ran: None when STAGE2 is off (unset = phase 2 default "none"), else the switch and
    STAGE2_MODEL / BASE_URL / MAX_TOKENS. Same off words as the search config (kosis_rag OFF). "prompt" (T3-81): the
    prompt in use, STAGE2_PROMPT or the service default. "effective": the request values that prompt sets by itself
    (v6m: reasoning off, 1024 tokens), present only when there are any."""
    from backend.app.config import DEFAULT_STAGE2_PROMPT
    from kosis_rag.llm.config import LLMConfig
    from kosis_rag.rerank import selectors
    from kosis_rag.schemas.resources import OFF

    name = (env.get("STAGE2") or "none").strip().lower()
    if name in OFF:
        return None
    record = {"stage2": name, **{k.lower(): env.get(f"STAGE2_{k}") for k in ("MODEL", "BASE_URL", "MAX_TOKENS")},
              "prompt": (env.get("STAGE2_PROMPT") or "").strip().lower() or DEFAULT_STAGE2_PROMPT}
    if (env.get("STAGE2_REASONING") or "").strip():  # T3-74: recorded only when set, so older manifests keep their keys
        record["reasoning"] = env["STAGE2_REASONING"].strip().lower()
    if name in ("hcx", "gpt"):  # clova has no prompt
        given = LLMConfig(provider=selectors.STAGE2_LLM[name][0], model="", base_url=record["base_url"] or None,
                          thinking=(env.get("HCX_THINKING") or "none").strip().lower(), reasoning=record.get("reasoning"),
                          max_tokens=int(record["max_tokens"]) if (record["max_tokens"] or "").strip() else None)
        sent = selectors.request_config(given, record["prompt"])
        if changed := {f: getattr(sent, f) for f in ("reasoning", "max_tokens") if getattr(sent, f) != getattr(given, f)}:
            record["effective"] = changed
    return record


def rewrite_record(env) -> dict | None:
    """T3-72 query rewriting as it ran: None when AGENT_REWRITE is off (the default), else the mode and the model /
    server that wrote the sentences (REWRITE_*, defaulting to STAGE2_* as backend.app.config.agent_rewriter; no key)."""
    mode = (env.get("AGENT_REWRITE") or "off").strip().lower()
    if mode == "off":
        return None
    return {"mode": mode, "model": env.get("REWRITE_MODEL") or env.get("STAGE2_MODEL"),
            "base_url": env.get("REWRITE_BASE_URL") or env.get("STAGE2_BASE_URL")}


def answer_checks_record(env) -> dict:
    """T3-109 answer checks as asked of the run: AGENT_REGION_CHECK and AGENT_CALC_CHECK (default off)."""
    return {"region": (env.get("AGENT_REGION_CHECK") or "off").strip().lower(),
            "calc": (env.get("AGENT_CALC_CHECK") or "off").strip().lower()}


def stat_policy_record(env) -> dict | None:
    """T1-34 phase 1 plan policy as it ran (backend.app.config.stat_policy; no key): None when every STAT_* switch is
    unset, else the switches and the planning model's name / server."""
    names = ("STAT_CONFIDENCE", "STAT_FALLBACK", "STAT_PLAN_LAYOUT", "STAT_PLAN_MODEL", "STAT_PLAN_BASE_URL",
             "STAT_PLAN_MAX_TOKENS", "STAT_GROUP_SUM", "STAT_FILL_LOG", "STAT_TODAY", "STAT_RANK_TOTALS",
             "STAT_COND_FILL", "STAT_ASK_KIND", "STAT_JSON_PLAN", "STAT_JSON_CHECKS", "STAT_PLAN_CHECK", "STAT_TABLE_REWRITE",
             "STAT_CONF_GATE", "STAT_MULTI_NAMES", "STAT_MULTI_MODE", "STAT_SINGLE_MODE", "STAT_ASK_SHAPE",
             "STAT_REGION_SHORT", "STAT_PERIOD_CAP", "STAT_RANK_N", "STAT_ANSWER_PICK",
             "STAT_CHECK_LOG", "STAT_YEAR_WIDE", "STAT_PROJ_NOTE", "STAT_CHECK_FAIL", "STAT_CHECK_ASKED", "STAT_SUBTOTAL_FIX",  # T3-120
             "STAT_CHECK_CLAIMS", "STAT_RATIO_DIR", "STAT_RATE_GATE")  # T3-128, T3-129, T3-130
    record = {name.lower(): env.get(name) for name in names if env.get(name)}
    if today := (env.get("STAT_TODAY") or "").strip().lower():
        # T3-82: the date it was, so the run can be repeated; agent_today: the steps of this repo count from the run's day
        record["agent_today"] = dt.date.today().isoformat()
        if today == "today":
            record["stat_today"] = record["agent_today"]
    else:
        record.pop("stat_today", None)  # blanks only: no date
    if (env.get("STAT_PLAN_MODEL") or "").strip().lower() == "stage2":
        record |= {"stat_plan_model": f"stage2:{env.get('STAGE2_MODEL')}", "stat_plan_base_url": env.get("STAGE2_BASE_URL")}
    return record or None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "missing"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()



def calc_ref(paths: list[Path]) -> dict:
    """One golden ref for report_html: one file as is, several as joined paths and a hash over their hashes."""
    shas = [sha256(p) for p in paths]
    return {"path": " + ".join(os.path.relpath(p.resolve(), ROOT) for p in paths),
            "sha256": shas[0] if len(shas) == 1 else hashlib.sha256("".join(shas).encode()).hexdigest(),
            **({"files": dict(zip((p.name for p in paths), shas))} if len(paths) > 1 else {})}


def owner_section(layer: str, rows: list[dict], summary: dict) -> str:
    """'Who fixes it' for one run: the task's owners() lines (L0 / L2 data side, L1 search, L3 / L4 summarize_stat)."""
    task = TASKS[layer]
    return common.owner_section(task.owners(rows, summary)) if hasattr(task, "owners") else ""


def main(argv: list[str] | None = None) -> Path:
    """Run one layer; returns the run folder (evals.suite reads it)."""
    parser = argparse.ArgumentParser(description="Run one evaluation layer (L1 retrieval, L3 calculation, e2e).")
    parser.add_argument("--layer", choices=("l0", "l1", "l2", "ablation", "l012", "l3", "e2e", "agent", "ragas", "online", "rules", "decompose"), required=True)  # e2e: first part of L4
    parser.add_argument("--splitter", choices=("rules", "llm", "llm-direct", "graph"), default="rules",
                        help="decompose: split_by_rules | split_question (27B on deferred turns) | the 27B splitter on every turn | the whole graph (T3-124)")
    parser.add_argument("--items", help="decompose: only these item ids, comma-separated prefixes (e.g. DC-T5,DC-T9-02)")
    parser.add_argument("--stage", required=True, help="what this run measures, e.g. T2-04-bm25")
    parser.add_argument("--split", choices=("dev", "test", "all"), help="default: dev for l012 (the slot baselines), test otherwise")
    parser.add_argument("--retriever", default="bm25-catalog", help="l1, e2e: oracle (l1 only) | bm25-catalog | bm25-record | dense (old name: chroma)")
    parser.add_argument("--k", type=int, help="default 10; ragas: 5 (tables given to the judge as contexts)")
    parser.add_argument("--tau", type=float, help="ablation: fixed no-answer threshold (default: best F1 on dev). l1 has no tau: it grades the search's own refusals")
    parser.add_argument("--from-run", type=Path, help="l1, l3, e2e, agent: grade a past run folder instead of searching / calling the model (l1 reuses its retriever and k)")
    parser.add_argument("--slot-source", choices=("gold", "pred"), default="pred", help="ablation: query_golden labels or parse_query")
    parser.add_argument("--slots", default="year,cycle,region,dimension,measure", help="ablation: slots to switch")
    parser.add_argument("--golden", type=Path, default=GOLDEN, help="l0, l1, ablation, l012, e2e (§6.3 table slots by qid): retrieval golden (v2: retrieval_golden_v2.jsonl)")
    parser.add_argument("--query-golden", type=Path, default=QUERY_GOLDEN, help="l2, ablation, l012, e2e (§6.3 연도·지역 by qid): query golden (v2: query_golden_v2.jsonl)")
    parser.add_argument("--pool", type=Path, default=POOL, help="l1: judged pool for unjudged@k (v2: retrieval_pool_v2.csv)")
    parser.add_argument("--calc-golden", type=Path, nargs="+",
                        help="l3, e2e, ragas: calculation golden files (default calculation_golden.jsonl; e2e without it runs e2e_golden.jsonl scenarios)")
    parser.add_argument("--interval", type=float, default=0.0, help="l3, e2e: seconds between model calls")
    parser.add_argument("--llm", choices=("hcx", "mock"), default="hcx",
                        help="l3, e2e: hcx (HCX_API_KEY, costs) | mock (no call: checks the path, scores are not scores; not in ops_history)")
    parser.add_argument("--scenarios", type=Path, nargs="+", default=[AGENT_SCENARIOS],
                        help="agent: scenario files (T3-05), several run as one (sids must not repeat), e.g. multiturn + multiquery")
    parser.add_argument("--agent", help="agent, l3, e2e: module:function returning a compiled graph, run live "
                        "(l3 default: evals.runners.multiturn_dev:build with the oracle search; e2e default: backend.app.main:build_agent)")
    parser.add_argument("--oracle", action="store_true", help="agent: grade the perfect run (self-check, all 1.000)")
    parser.add_argument("--repeat", type=int, default=1, help="agent: runs per scenario for pass^k")
    parser.add_argument("--no-judge-cache", action="store_true", help="ragas: call the judge again (judge noise runs)")
    parser.add_argument("--no-record", action="store_true", help="ragas: keep this run out of quality_history.jsonl (experiments); "
                        "online: out of online_history and online_failures")
    parser.add_argument("--lookback", default="24h", help="online: Jaeger window of service traces (e.g. 24h, 7d)")
    parser.add_argument("--limit", type=int, default=500, help="online: at most this many service traces")
    parser.add_argument("--sample", type=int, default=40, help="online: answered turns the Ragas judge scores")
    parser.add_argument("--seed", type=int, default=0, help="online: sample seed")
    settings = parser.add_argument_group("settings (argument > shell > .env > default)")
    settings.add_argument("--env-file", type=Path, default=None, help="default: <repo>/.env (skipped when KOSIS_DOTENV=off)")
    settings.add_argument("--no-env-file", action="store_true", help="do not read any .env")
    for field, (name, what) in SEARCH_ARGS.items():
        settings.add_argument("--" + field.replace("_", "-"), type=int if field == "answer_k" else str,
                              help=f"{name}: {what}")
    args = parser.parse_args(argv)
    # T3-46: e2e without --calc-golden = the scenario path (e2e golden + its calc file); rules reads the same scenarios
    args.e2e_scenarios = args.layer == "e2e" and args.calc_golden is None
    if args.e2e_scenarios or args.layer == "rules":
        args.scenarios = [E2E_SCENARIOS] if args.scenarios == [AGENT_SCENARIOS] else args.scenarios
    args.calc_golden = args.calc_golden or [E2E_CALC if args.e2e_scenarios else CALC_GOLDEN]
    apply_settings(args)
    args.split = args.split or ("dev" if args.layer == "l012" else "test")
    args.k = args.k or (5 if args.layer == "ragas" else 10)

    args.telemetry = None  # set by a task that ran live (l1 / l3 / e2e: evals.runners.agent.tracing)
    rows, summary, report = TASKS[args.layer].run(args)
    # T3-32: spans went out live (one service kosis-agent, environment eval) when the OTLP endpoint is set
    live = args.telemetry is not None or (args.layer == "agent" and bool(args.agent))
    exported = live and bool(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"))
    if args.layer in ("l3", "e2e") and not args.e2e_scenarios:  # only these rows carry verdict/spans for trace.blame
        for r in rows:
            r["failure"] = trace.blame(r)
        summary["failures"] = dict(Counter(r["failure"]["stage"] for r in rows if r["failure"]))
        report += common.failure_section(rows, exported)
    elif "search_failures" in summary:  # L1 over the LangGraph search
        report += common.search_failure_section(rows, exported)
    if args.telemetry is not None:  # the verdict is known only now: link it to each live trace
        from evals.runners.agent import link_questions

        link_questions(args.telemetry[0], rows, args.layer)
    if args.layer == "ragas" and os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):  # scores onto each question's saved trace
        from evals.runners.agent import link_questions, tracing

        link_questions(tracing("ragas")[0], rows, "ragas", name="eval.ragas", attributes=ragas.span_attributes)
        exported = True
    if args.layer == "online" and os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):  # T3-43: onto the service turn's trace
        from evals.runners.agent import link_questions, tracing

        link_questions(tracing("online")[0], [r for r in rows if r["failure"] or r["faithfulness"] is not None], "online",
                       name="eval.online", attributes=online.span_attributes)
        exported = True
    if owners := owner_section(args.layer, rows, summary):  # right under the title: the first thing a teammate reads
        head, _, rest = report.partition("\n\n")
        report = f"{head}\n\n{owners}{rest}"
    if args.layer == "l012":  # per layer: L0 and filter-only rows carry latency 0.0 and would bury the L2 timings
        op = {name: ops.summarize([r for r in rows if r["layer"] == name]) for name in summary}
        report += "".join(common.ops_section(o, f"운영 지표 — {name}") for name, o in op.items())
    else:
        op = ops.summarize(rows)
        report += common.ops_section(op)
    live_llm = args.layer in ("l3", "e2e") and not args.from_run and not args.oracle  # runs that call summarize_stat now
    run_id = f"{dt.datetime.now():%Y%m%d-%H%M%S}-{args.stage}"
    out = REPORTS / run_id
    out.mkdir(parents=True)
    with (out / "results.jsonl").open("w", encoding="utf-8") as f:
        f.writelines(json.dumps(r, ensure_ascii=False, default=str) + "\n" for r in rows)
    ref = lambda path: {"path": os.path.relpath(path.resolve(), ROOT), "sha256": sha256(path)}  # noqa: E731
    golden = {"l2": args.query_golden}.get(args.layer, args.golden)
    slotted = args.layer in ("ablation", "l012")
    manifest = {
        "run_id": run_id, "layer": args.layer, "stage": args.stage, "split": args.split,
        "golden": {"l0·l1": ref(args.golden), "l2": ref(args.query_golden)} if args.layer == "l012"
        else calc_ref(args.scenarios + args.calc_golden) if args.layer == "e2e" and args.e2e_scenarios
        else calc_ref(args.calc_golden) if args.layer in ("l3", "e2e", "ragas") else calc_ref(args.scenarios) if args.layer in ("agent", "rules")
        else ref(decompose.DECOMPOSE_GOLDEN) if args.layer == "decompose"
        else ref(golden),
        "source_snapshot": {"tables.jsonl": sha256(TABLES)},
        # T3-41: the alternate gold tables e2e grading and locate() read (a label change moves e2e and ragas numbers)
        "alternates": ref(alternates.ALTERNATES) if args.layer in ("l3", "e2e") else None,
        "git": git("rev-parse", "HEAD"), "git_dirty": bool(git("status", "--porcelain")),
        "vendor_phase1": git("-C", "vendor/phase1", "rev-parse", "HEAD"),
        # phase 2 too: its search code and stage 2 prompt (e.g. v3 -> v4 at 3f76487) move L1 / L2 / e2e numbers
        "vendor_phase2": git("-C", "vendor/phase2", "rev-parse", "HEAD"),
        "retriever": args.retriever if args.layer in ("l1", "ablation", "l012") else None,
        "top_k": args.k if args.layer in ("l1", "ablation", "l012", "ragas") else None,
        # which stage 2 model / server / output cap ran (the key is not written); None when STAGE2 is off, so a run with
        # STAGE2=none does not show the .env model as if it had run (T3-69: the manifest named a re-ranker that never ran)
        "stage2_llm": stage2_record(os.environ),
        "agent_rewrite": rewrite_record(os.environ) if args.layer in ("agent", "e2e") else None,  # T3-72
        "agent_understand": ((os.environ.get("AGENT_UNDERSTAND") or "split").strip().lower()
                             if args.layer in ("agent", "e2e") else None),  # T3-108
        "agent_multi_search": ((os.environ.get("AGENT_MULTI_SEARCH") or "off").strip().lower()
                               if args.layer in ("agent", "e2e") else None),  # T3-73
        # T3-109: answer checks in the summarize_stat tool (l3 runs the tool too); a runner without them ran off
        "answer_checks": answer_checks_record(os.environ) if args.layer in ("agent", "e2e", "l3") else None,
        "stat_policy": stat_policy_record(os.environ) if args.layer in ("agent", "e2e", "l3") else None,  # T1-34, T3-79: l3
        # the default l3 graph does not split questions (multiturn_dev.build); a regrade runs no graph
        "l3_split": "off" if args.layer == "l3" and not args.agent and not args.from_run else None,
        "slot_source": "gold,pred" if args.layer == "l012" else args.slot_source if slotted else None,
        "slots": args.slots if slotted else None,
        "from_run": str(args.from_run) if args.from_run else None,
        "summary": summary,
        "ops": op,
        "agent": (args.agent or ("oracle" if args.oracle else "from-run")) if args.layer == "agent"
        else args.agent if args.layer in ("l3", "e2e") else None,
        "llm": args.llm if live_llm else None,
        "jaeger": {"ui": trace.JAEGER_UI, "service": SERVICE, "environment": "eval", "layer": args.layer} if exported else None,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (out / "ops.json").write_text(json.dumps(op, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "report.md").write_text(report, encoding="utf-8")
    if args.layer == "ragas" and not args.no_record:  # T3-19: gate metrics for tests/test_quality_gate.py (CI)
        quality.record(run_id, args.stage, summary)
    if args.layer == "online" and not args.no_record:  # T3-43: local online history (traffic, never committed)
        online.record_history(run_id, summary)
    if args.llm == "mock" and live_llm:
        pass  # a mock run checks the path; its numbers stay out of the committed history
    elif args.from_run or args.oracle or args.layer in ("online", "rules") or (args.layer == "decompose" and (args.splitter == "rules" or args.items)):  # oracle / rules: nothing ran, no latency or tokens
        pass  # a regrade copies the past run's latencies and tokens; online traffic stays out of the committed history
    elif args.layer == "l012":
        for name, o in op.items():
            ops.append_history(run_id, name, args.stage, {"l0": "registry", "l2": "parse_query"}.get(name, args.retriever), o)
    else:
        ops.append_history(run_id, args.layer, args.stage, TASKS[args.layer].target(args, op), op)
    report_html.write(out)  # every layer (T3-20); l0 / l2 / ablation show report.md as HTML, dedicated charts when they are presented
    print(report)
    print(f"-> {out}")
    return out


def exit_code(out: Path) -> int:
    """0, or DEGRADED_EXIT for an online run that found a drop (T3-43)."""
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    return DEGRADED_EXIT if m["layer"] == "online" and m["summary"].get("degraded") else 0


if __name__ == "__main__":
    raise SystemExit(exit_code(main()))
