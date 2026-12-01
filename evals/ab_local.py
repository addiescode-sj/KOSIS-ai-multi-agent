"""Before -> after e2e experiment on this Mac, the same order as the local Colab notebook colab/t3_03_e2e_eval_gpu.ipynb
(kept out of the repo; README section 11 says how to get it):
base -> after [-> A/A with --aa] -> evals.compare -> Jaeger node / ops metrics -> compare report.html.
Steps to prepare and run: evals/README.md section 12.

    export PYTHONPATH=.:src:vendor/phase2/src:vendor/phase1:vendor/phase1/src
    uv run python -m evals.ab_local --sample-only         # write and describe the sample only
    uv run python -m evals.ab_local                       # T3-03: base 9949fc96 vs main, a diverse 30-question sample
    uv run python -m evals.ab_local --n 0                 # the whole e2e golden (120)
    uv run python -m evals.ab_local --base-ref <sha> --after-ref <branch> --experiment T3-xx-slug

- Each arm runs in its own git worktree under .ab/<sha12> with its OWN submodule pins (phase 1 / phase 2 differ between
  commits). data/, evals/datasets/, evals/reports/ and .env are links to this checkout's, so both arms share the data,
  the vector index named in .env, the golden sample and one reports folder.
- Inference servers come from .env as usual (e.g. Qwen through `ssh -N kosis-tunnel`). The vLLM is shared with the
  service: announce large runs.
- Spans go to the local Jaeger (`docker compose --profile obs up -d jaeger`, started here when it is not running) with
  the resource tags kosis.eval.run / kosis.eval.arm, so each run's traces are read back apart (jaeger_ops.json).
- The sample (sample_diverse) keeps every question type (source) and spreads the picks over surveys, tables,
  organizations and answer shapes (single table / multi table / refusal). A sample run is compared only with runs of
  the same sample file (evals.compare checks the golden hash).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHONPATH = ".:src:vendor/phase2/src:vendor/phase1:vendor/phase1/src"
SHARED = ("data", "evals/datasets", "evals/reports", ".env")
REPORTS = ROOT / "evals" / "reports"
SERVICE = "kosis-agent"
SMOKE = """
import time
from kosis_agent.envfile import load_env_file
load_env_file()
from backend.app.main import build_agent
from kosis_agent.graph.state import chat_result
g = build_agent()
t = time.time(); r = chat_result(g.invoke({"messages": [("user", "2024년 서울 출생아 수 알려줘")]}, {"configurable": {"thread_id": "smoke"}}))
print(f"({time.time()-t:.1f}s) outcome={r.outcome}", (r.answer or '')[:120])
"""


# ---------------------------------------------------------------- sample


def features(scenario: dict, survey_of: dict[str, str], multi_qids: set[str]) -> dict[str, str]:
    """What a diverse sample spreads over: survey, table, organization and answer shape (first turn)."""
    e = scenario["turns"][0]["expect"]
    key = e.get("table_key") or "none"
    multi = e.get("calc_qid") in multi_qids or bool(e.get("calc_qids"))
    return {"survey": survey_of.get(key, "none"), "table": key, "org": key.split("_")[0],
            "shape": "refuse" if e.get("refuse") else "multi" if multi else "single"}


def quotas(counts: dict[str, int], n: int) -> dict[str, int]:
    """Questions per source: proportional, at least 1 per source (when n allows), never more than the source has."""
    total = sum(counts.values())
    q = {s: min(c, max(1, round(n * c / total))) for s, c in counts.items()}
    while sum(q.values()) > n and any(v > 1 for v in q.values()):
        q[max((s for s in q if q[s] > 1), key=lambda s: q[s])] -= 1
    while sum(q.values()) < min(n, total):
        q[max((s for s in q if q[s] < counts[s]), key=lambda s: counts[s] - q[s])] += 1
    return q


WEIGHTS = {"survey": 3.0, "table": 2.0, "shape": 1.5, "org": 1.0}


def sample_diverse(rows: list[dict], n: int, survey_of: dict[str, str], multi_qids: set[str], seed: int = 0) -> list[dict]:
    """n scenarios covering every source, greedily picking the one whose survey / table / org / shape is least seen.

    ponytail: greedy max-coverage, not an optimal design; fine for 120 rows. Deterministic for a seed."""
    if not n or n >= len(rows):
        return list(rows)
    rng = random.Random(seed)
    pools: dict[str, list[dict]] = {}
    for d in rows:
        pools.setdefault(d.get("source"), []).append(d)
    for pool in pools.values():
        rng.shuffle(pool)
    left = quotas({s: len(p) for s, p in pools.items()}, n)
    seen: dict[str, Counter] = {f: Counter() for f in WEIGHTS}
    picked: list[dict] = []
    while any(left.values()):
        for source in sorted(pools, key=lambda s: -left[s]):   # round robin, larger quotas first
            if not left[source]:
                continue
            pool = pools[source]
            score = lambda d: sum(w / (1 + seen[f][features(d, survey_of, multi_qids)[f]]) for f, w in WEIGHTS.items())  # noqa: E731
            best = max(pool, key=score)   # max keeps the first of equal scores: the shuffled order breaks ties
            pool.remove(best)
            for f, v in features(best, survey_of, multi_qids).items():
                seen[f][v] += 1
            picked.append(best)
            left[source] -= 1
    order = {d["sid"]: i for i, d in enumerate(rows)}
    return sorted(picked, key=lambda d: order[d["sid"]])


def write_sample(n: int, seed: int, experiment: str, sids: list[str] | None = None) -> tuple[Path, str]:
    """(golden file, sample tag). The hand-added labels.review field is dropped, as the notebook does.
    `sids` picks those scenarios instead of a diverse sample (e.g. the clarify questions of one change, T3-69)."""
    rows = [json.loads(line) for line in open(ROOT / "evals/datasets/e2e_golden.jsonl", encoding="utf-8")]
    for d in rows:
        for t in d.get("turns", []):
            (t.get("expect") or {}).get("labels", {}).pop("review", None)
    rows = [d for d in rows if d.get("split", "test") == "test"]
    survey_of = {r["key"]: r["survey_name"] for r in csv.DictReader(open(ROOT / "data/tables.csv", encoding="utf-8-sig"))}
    calc = [json.loads(line) for line in open(ROOT / "evals/datasets/e2e_golden_calc.jsonl", encoding="utf-8")]
    multi = {c["qid"] for c in calc if c.get("table_keys")}
    if sids:
        unknown = set(sids) - {d["sid"] for d in rows}
        if unknown:
            raise SystemExit(f"--sids not in the e2e golden: {sorted(unknown)}")
        picked = [d for d in rows if d["sid"] in set(sids)]
        tag = f"sids{len(picked)}"
    else:
        picked = sample_diverse(rows, n, survey_of, multi, seed)
        tag = f"n{len(picked)}s{seed}" if len(picked) < len(rows) else "all"
    path = ROOT / "evals/datasets/ab" / f"{experiment}-{tag}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in picked), encoding="utf-8")
    f = [features(d, survey_of, multi) for d in picked]
    print(f"sample {tag}: {len(picked)} questions, {len({d['source'] for d in picked})}/{len({d['source'] for d in rows})} types, "
          f"{len({x['survey'] for x in f})} surveys, {len({x['table'] for x in f})} tables, "
          f"{len({x['org'] for x in f})} orgs, shapes {dict(Counter(x['shape'] for x in f))}\n  by type: {dict(Counter(d['source'] for d in picked))}\n  -> {path}")
    return path, tag


# ---------------------------------------------------------------- trees


def git(*args: str, cwd: Path = ROOT) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout.strip()


def tree(sha: str) -> Path:
    """A worktree of this commit with its own submodule pins, the shared paths linked to this checkout."""
    path = ROOT / ".ab" / sha[:12]
    if not path.exists():
        git("worktree", "add", "-q", "--detach", str(path), sha)
        git("submodule", "update", "--init", "-q", cwd=path)
    assert git("rev-parse", "HEAD", cwd=path) == sha, f"{path} is not at {sha[:8]}: remove it (git worktree remove) and re-run"
    for p in SHARED:
        link, target = path / p, ROOT / p
        if link.is_symlink():
            continue
        if link.is_dir():
            shutil.rmtree(link)
        elif link.exists():
            link.unlink()
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)
    return path


# ---------------------------------------------------------------- Jaeger


def jaeger_up(ui: str) -> bool:
    try:
        urllib.request.urlopen(f"{ui}/api/services", timeout=3)  # noqa: S310 - local Jaeger
        return True
    except OSError:
        return False


def _tags(items) -> dict:
    return {t["key"]: t.get("value") for t in items or []}


def jaeger_traces(ui: str, run_tag: str, start_us: int | None = None, end_us: int | None = None, limit: int = 5000) -> list[dict]:
    """Traces of one run: the run's time window (the whole store when unknown), then its kosis.eval.run process tag."""
    end_us = end_us or int(time.time() * 1e6)
    start_us = start_us or end_us - 30 * 86400 * 10**6
    q = urllib.parse.urlencode({"service": SERVICE, "start": start_us, "end": end_us, "limit": limit})
    with urllib.request.urlopen(f"{ui}/api/traces?{q}", timeout=120) as resp:  # noqa: S310 - local Jaeger
        data = json.loads(resp.read()).get("data") or []
    return [t for t in data if any(_tags(p.get("tags")).get("kosis.eval.run") == run_tag for p in (t.get("processes") or {}).values())]


def _pct(v: list[float], q: int) -> float | None:
    if not v:
        return None
    return statistics.quantiles(v, n=100, method="inclusive")[q - 1] if len(v) > 1 else v[0]


def trace_ops(traces: list[dict]) -> dict:
    """Turn, graph-node, tool and LLM metrics (ms) of one run's Jaeger traces. Span kinds follow
    kosis_agent.observability.tracing: root invoke_agent = a turn, "execute_tool <name>" = tool, gen_ai.operation.name=chat
    = LLM call, any other span = a graph node ("<tool> › <node>" when it runs inside a tool)."""
    turns, groups = [], {}
    for t in traces:
        root = next((s for s in t["spans"] if s["operationName"] == "invoke_agent"), None)
        if root is None:   # eval.question / eval.scenario link spans: no agent turn
            continue
        by_id = {s["spanID"]: s for s in t["spans"]}
        parent = {s["spanID"]: next((r["spanID"] for r in s.get("references") or [] if r.get("refType") == "CHILD_OF"), None)
                  for s in t["spans"]}
        rt = _tags(root.get("tags"))
        turn = {"ms": root["duration"] / 1000, "llm_calls": 0, "in": 0, "out": 0, "graph_steps": 0, "tool_calls": 0, "errors": 0,
                "outcome": "error" if rt.get("otel.status_code") == "ERROR" else rt.get("kosis.outcome") or "unknown"}
        for s in t["spans"]:
            if s is root:
                continue
            tg, name = _tags(s.get("tags")), s["operationName"]
            up, tool = parent[s["spanID"]], None
            while up in by_id:   # nearest tool above this span
                if by_id[up]["operationName"].startswith("execute_tool "):
                    tool = by_id[up]["operationName"].removeprefix("execute_tool ")
                    break
                up = parent[up]
            tin, tout = int(tg.get("gen_ai.usage.input_tokens") or 0), int(tg.get("gen_ai.usage.output_tokens") or 0)
            if tg.get("gen_ai.operation.name") == "chat":
                kind, key = "llm", str(tg.get("gen_ai.request.model") or name)
                turn["llm_calls"] += 1
                turn["in"] += tin
                turn["out"] += tout
            elif name.startswith("execute_tool "):
                kind, key = "tool", name.removeprefix("execute_tool ")
                turn["tool_calls"] += 1
            else:
                kind, key = "node", f"{tool} › {name}" if tool else name
                turn["graph_steps"] += tool is None
            error = tg.get("otel.status_code") == "ERROR" or tg.get("error") is True
            turn["errors"] += error
            g = groups.setdefault((kind, key), {"durs": [], "errors": 0, "turns": set(), "in": 0, "out": 0})
            g["durs"].append(s["duration"] / 1000)
            g["errors"] += error
            g["turns"].add(t["traceID"])
            if kind == "llm":
                g["in"] += tin
                g["out"] += tout
        turns.append(turn)
    n, total = len(turns), sum(t["ms"] for t in turns)
    lat = [t["ms"] for t in turns]
    mean = lambda k: statistics.fmean(t[k] for t in turns) if turns else None  # noqa: E731
    out = {"turn": {"n": n, "p50_ms": _pct(lat, 50), "p95_ms": _pct(lat, 95), "mean_ms": statistics.fmean(lat) if lat else None,
                    "error_rate": sum(t["outcome"] == "error" for t in turns) / n if n else 0.0,
                    "span_error_turn_rate": sum(t["errors"] > 0 for t in turns) / n if n else 0.0,
                    "outcomes": dict(Counter(t["outcome"] for t in turns)),
                    "graph_steps_mean": mean("graph_steps"), "tool_calls_mean": mean("tool_calls"), "llm_calls_mean": mean("llm_calls"),
                    "input_tokens_mean": mean("in"), "output_tokens_mean": mean("out")},
           "node": {}, "tool": {}, "llm": {}}
    for (kind, key), g in sorted(groups.items(), key=lambda kv: -sum(kv[1]["durs"])):
        d = g["durs"]
        out[kind][key] = {"calls": len(d), "turns": len(g["turns"]), "calls_per_turn": len(d) / n if n else 0.0,
                          "p50_ms": _pct(d, 50), "p95_ms": _pct(d, 95), "mean_ms": statistics.fmean(d),
                          "error_rate": g["errors"] / len(d),
                          # share of the summed turn latency; nested spans overlap, so shares do not add up to 1
                          "time_share": sum(d) / total if total else 0.0}
        if kind == "llm":
            out[kind][key].update(input_tokens=g["in"], output_tokens=g["out"])
    return out


# ---------------------------------------------------------------- runs


def report_dir(stage: str, sha: str) -> Path | None:
    """The latest finished run folder of this stage made by this commit."""
    found = [d for d in sorted(REPORTS.iterdir()) if d.name.endswith(stage) and (d / "manifest.json").exists()
             and json.loads((d / "manifest.json").read_text(encoding="utf-8")).get("git") == sha]
    return found[-1] if found else None


def run_arm(arm: str, path: Path, sha: str, stage: str, golden: Path, env: dict, log: Path) -> Path:
    print(time.strftime("%H:%M"), "start", arm, stage)
    run_env = dict(env, OTEL_RESOURCE_ATTRIBUTES=f"kosis.eval.run={stage},kosis.eval.arm={arm},vcs.revision={sha[:12]}")
    with open(log, "w") as out:
        p = subprocess.Popen([sys.executable, "-m", "evals.run_eval", "--layer", "e2e", "--stage", stage, "--scenarios", str(golden)],
                             cwd=path, env=run_env, stdout=out, stderr=subprocess.STDOUT)
        while p.poll() is None:
            time.sleep(30)
            lines = [line for line in log.read_text(errors="ignore").splitlines() if line.startswith("[")]
            print(time.strftime("%H:%M"), arm, lines[-1][:100] if lines else "(starting)")
    d = report_dir(stage, sha)
    if p.returncode or d is None:
        raise SystemExit(f"{arm} run failed (exit {p.returncode}), log {log}:\n" + log.read_text(errors="ignore")[-2000:])
    print(time.strftime("%H:%M"), arm, "done ->", d)
    return d


def write_jaeger_ops(ui: str | None, run: Path, arm: str, stage: str, window: tuple[int, int] | None) -> None:
    if not ui:
        return
    try:
        traces = jaeger_traces(ui, stage, *(window or (None, None)))
    except OSError as e:   # tracing is a side report: a Jaeger outage must not lose the run
        print("jaeger ops skipped:", e)
        return
    ops = {"run": stage, "arm": arm, "jaeger_traces": len(traces), **trace_ops(traces)}
    (run / "jaeger_ops.json").write_text(json.dumps(ops, ensure_ascii=False, indent=2), encoding="utf-8")
    t = ops["turn"]
    print(f"  jaeger {arm}: {t['n']} turns, p50 {t['p50_ms'] or 0:.0f}ms p95 {t['p95_ms'] or 0:.0f}ms, "
          f"nodes/turn {t['graph_steps_mean'] or 0:.1f}, llm/turn {t['llm_calls_mean'] or 0:.1f}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--experiment", default="T3-03-react-vs-pre")
    ap.add_argument("--base-ref", default="9949fc96", help="baseline commit (default: before the ReAct rewrite, T3-03)")
    ap.add_argument("--after-ref", default="main")
    ap.add_argument("--n", type=int, default=30, help="questions in the diverse sample; 0 = the whole golden")
    ap.add_argument("--seed", type=int, default=0)
    # A/A is off by default: a full run takes ~50 min per arm locally (README 12); turn it on for a session never checked
    ap.add_argument("--aa", action="store_true", help="also run the baseline again (A/A session check)")
    ap.add_argument("--no-smoke", action="store_true", help="skip the one-question check of each arm")
    ap.add_argument("--jaeger-ui", default="http://127.0.0.1:16686", help="'' = no Jaeger")
    ap.add_argument("--sample-only", action="store_true", help="write and describe the sample, run nothing")
    ap.add_argument("--sids", help="comma-separated scenario ids (e.g. H002,H024) instead of --n; a file path holds one per line")
    args = ap.parse_args(argv)

    sids = None
    if args.sids:
        text = Path(args.sids).read_text(encoding="utf-8") if Path(args.sids).is_file() else args.sids
        sids = [s.strip() for s in text.replace(",", "\n").splitlines() if s.strip()]
    golden, tag = write_sample(args.n, args.seed, args.experiment, sids)
    if args.sample_only:
        return 0
    shas = {"base": git("rev-parse", args.base_ref), "after": git("rev-parse", args.after_ref)}
    trees = {k: tree(v) for k, v in shas.items()}
    for k in trees:
        print(f"{k:5} {git('log', '--oneline', '-1', cwd=trees[k])}\n      {git('submodule', 'status', cwd=trees[k]).replace(chr(10), ' | ')}")
    deps = {k: set(json.dumps(x) for x in __import__("tomllib").loads((p / "pyproject.toml").read_text())["project"]["dependencies"])
            for k, p in trees.items()}
    if deps["base"] != deps["after"]:
        print("WARNING: the arms' dependencies differ; both run on this venv:", deps["base"] ^ deps["after"])

    ui = args.jaeger_ui.rstrip("/") or None
    if ui and not jaeger_up(ui):
        print("starting Jaeger: docker compose --profile obs up -d jaeger")
        subprocess.run(["docker", "compose", "--profile", "obs", "up", "-d", "jaeger"], cwd=ROOT, check=False)
        for _ in range(15):
            if jaeger_up(ui):
                break
            time.sleep(2)
        else:
            raise SystemExit(f"Jaeger is not reachable at {ui}: start it, or pass --jaeger-ui '' to run without node metrics")
    env = dict(os.environ, PYTHONPATH=PYTHONPATH, PYTHONUNBUFFERED="1")
    if ui:   # shell values win over .env (kosis_agent.envfile)
        env.update(OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4317", JAEGER_UI_URL=ui)

    if not args.no_smoke:
        for k in ("base", "after"):
            r = subprocess.run([sys.executable, "-c", SMOKE], cwd=trees[k], env=env, capture_output=True, text=True)
            print("smoke", k, r.stdout.strip()[-300:] or "(no output)")
            if r.returncode:
                raise SystemExit(f"smoke {k} failed:\n" + r.stderr[-2000:])

    arms = {"base": "base", "after": "after", **({"aa": "base"} if args.aa else {})}   # arm -> tree
    stages = {a: f"{args.experiment}-e2e-{a}-{tag}" for a in arms}
    logs = ROOT / ".ab" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    runs: dict[str, Path] = {}
    for arm, t in arms.items():
        sha = shas[t]
        if d := report_dir(stages[arm], sha):
            print(arm, "already done:", d)
            if not (d / "jaeger_ops.json").exists():
                write_jaeger_ops(ui, d, arm, stages[arm], None)
            runs[arm] = d
            continue
        start = int(time.time() * 1e6)
        runs[arm] = run_arm(arm, trees[t], sha, stages[arm], golden, env, logs / f"{stages[arm]}.log")
        time.sleep(5)   # the exporter's last batch reaches Jaeger
        write_jaeger_ops(ui, runs[arm], arm, stages[arm], (start, int(time.time() * 1e6)))

    cmd = [sys.executable, "-m", "evals.compare", "--base", str(runs["base"]), "--after", str(runs["after"]), "--scenarios", str(golden)]
    if "aa" in runs:
        cmd += ["--aa", str(runs["aa"])]
    r = subprocess.run(cmd, cwd=trees["after"], env=env, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("compare refused or failed:\n" + r.stderr[-2000:])
    print(r.stdout.rsplit("saved:", 1)[0])
    cdir = Path(r.stdout.strip().splitlines()[-1].removeprefix("saved: "))
    cdir = cdir if cdir.is_absolute() else trees["after"] / cdir
    from evals.ab_report import write as write_report

    page = write_report(runs["base"], runs["after"], cdir.resolve(), ui)
    print("compare report:", page)
    for a, d in runs.items():
        print(f"{a:5} report: {d / 'report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
