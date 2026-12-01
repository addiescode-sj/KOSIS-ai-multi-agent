"""One report.html for a before -> after e2e experiment, checked against the Jaeger traces of both runs.

    python -m evals.ab_report --base evals/reports/<base run> --after evals/reports/<after run> \
        --compare evals/reports/compare-<base>-vs-<after> [--jaeger-ui http://127.0.0.1:16686]

Layout: ① base and ② after, each as a whole e2e result (evaluation metrics, ops metrics, outcome vs golden, failure
stage and error counts, where the time goes per graph node, the Jaeger cross-check, and every question with its
failure stage, output, node path and waterfall), then ③ the before -> after comparison (verdict, every metric side by
side with its direction, outcome mix, per-type pass rate, question transitions, changed questions, node time).

Jaeger cross-check: each result row is joined to its trace by trace id; latency (within 10 %), LLM call count and
outcome are compared, so a number in the page is backed by the trace or the mismatch is listed. Without a reachable
Jaeger the page still renders from results.jsonl and jaeger_ops.json.
Colors: base = categorical slot 1 (blue), after = slot 2 (orange), golden = neutral gray; status colors only for
better / worse, always with an arrow and a word (evals/report_html.py palette, validated with the dataviz script).
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from evals.ab_local import ROOT, _tags, jaeger_traces, jaeger_up
from evals.report_html import CSS, esc, hbar_groups, hbars, legend, tool_chips, waterfall

ARMS = {"base": ("--series-1", "base · 구조화 전"), "after": ("--series-2", "after · ReAct")}
OUTCOMES = ["answered", "refused", "clarify", "error"]
OUTCOME_KO = {"answered": "답함", "refused": "거절", "clarify": "되묻기", "error": "오류", None: "—"}

# failure stage of a non-passing turn: first rule that matches (graph order: understand -> search -> statistics -> answer)
STAGES = [
    ("실행 오류", lambda e, o, g: "run_failure" in e),
    ("질의 이해 · 불필요한 되묻기", lambda e, o, g: o == "clarify" and g != "clarify"),
    ("질의 이해 · 되묻기 놓침", lambda e, o, g: g == "clarify" and o != "clarify"),
    ("거절 판단", lambda e, o, g: bool({"false_refusal", "missed_refusal"} & e)),
    ("도구 호출", lambda e, o, g: bool({"missing_call", "extra_call", "wrong_order"} & e)),
    ("검색 · 표 선택", lambda e, o, g: bool({"wrong_args", "lost_state"} & e)),
    ("계산 (실전 1)", lambda e, o, g: "wrong_numbers" in e),
    ("답 문장 (숫자 근거·출처)", lambda e, o, g: bool({"unsupported_final_number", "missing_source"} & e)),
    ("차트", lambda e, o, g: any(x.startswith("chart") or x == "wrong_chart_type" for x in e)),
]


def stage_of(r: dict) -> str:
    if r["passed"]:
        return "—"
    e, o, g = set(r.get("errors") or []), r["_pred"], r["_gold"]
    return next((label for label, rule in STAGES if rule(e, o, g)), "기타 (라벨·순서)")


# ---------------------------------------------------------------- data


def _tid(x: str | None) -> str:
    return (x or "").lower().lstrip("0")


def trace_summary(t: dict) -> dict:
    """Graph-node path, LLM calls, error spans, duration and outcome of one Jaeger trace."""
    spans = t["spans"]
    by_id = {s["spanID"]: s for s in spans}
    parent = {s["spanID"]: next((r["spanID"] for r in s.get("references") or [] if r.get("refType") == "CHILD_OF"), None) for s in spans}
    root = next(s for s in spans if s["operationName"] == "invoke_agent")

    def in_tool(s):
        up = parent[s["spanID"]]
        while up in by_id:
            if by_id[up]["operationName"].startswith("execute_tool "):
                return True
            up = parent[up]
        return False

    tags = {s["spanID"]: _tags(s.get("tags")) for s in spans}
    llm = [s for s in spans if tags[s["spanID"]].get("gen_ai.operation.name") == "chat"]
    # path = the agent graph's own nodes only (direct children of the turn); sub-steps inside a node stay in the waterfall
    nodes = sorted((s for s in spans if parent[s["spanID"]] == root["spanID"] and s not in llm
                    and not s["operationName"].startswith("execute_tool ") and not in_tool(s)), key=lambda s: s["startTime"])
    path: list[str] = []
    for s in nodes:
        if not path or path[-1] != s["operationName"]:
            path.append(s["operationName"])
    errors = [s["operationName"] for s in spans if tags[s["spanID"]].get("otel.status_code") == "ERROR" or tags[s["spanID"]].get("error") is True]
    rt = tags[root["spanID"]]
    return {"ms": root["duration"] / 1000, "llm": len(llm), "path": path, "errors": errors,
            "outcome": "error" if rt.get("otel.status_code") == "ERROR" else rt.get("kosis.outcome")}


def load_arm(run: Path, ui: str | None) -> dict:
    m = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in (run / "results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    ops = json.loads((run / "ops.json").read_text(encoding="utf-8")) if (run / "ops.json").exists() else {}
    jops = json.loads((run / "jaeger_ops.json").read_text(encoding="utf-8")) if (run / "jaeger_ops.json").exists() else {}
    golden_name = next(iter((m.get("golden") or {}).get("files") or {"e2e_golden.jsonl": ""}))
    gpath = next((ROOT / "evals/datasets").rglob(golden_name), ROOT / "evals/datasets/e2e_golden.jsonl")
    source = {d["sid"]: d.get("source", "?") for d in map(json.loads, gpath.read_text(encoding="utf-8").splitlines()) if d}
    traces = {}
    if ui and jaeger_up(ui):
        traces = {_tid(t["traceID"]): trace_summary(t) for t in jaeger_traces(ui, m["stage"])
                  if any(s["operationName"] == "invoke_agent" for s in t["spans"])}
    for r in rows:
        r["_source"] = source.get(r["sid"], "?")
        r["_gold"] = (r.get("gold_labels") or {}).get("outcome")
        r["_trace"] = traces.get(_tid(r.get("trace_id")))
        r["_pred"] = (r.get("pred_labels") or {}).get("outcome") or (r["_trace"] or {}).get("outcome") or ("error" if r.get("error") else None)
        r["_stage"] = stage_of(r)
    return {"run": run, "m": m, "rows": rows, "ops": ops, "jops": jops, "jaeger": bool(traces)}


def cross_check(rows: list[dict]) -> dict:
    """results.jsonl vs Jaeger per question: trace found, latency within 10 %, LLM call count, outcome."""
    found = [r for r in rows if r["_trace"]]
    lat = [r for r in found if abs(r["_trace"]["ms"] - r.get("latency_ms", 0)) <= max(0.10 * r["_trace"]["ms"], 50)]
    llm = [r for r in found if r["_trace"]["llm"] == r.get("llm_calls", 0)]
    out = [r for r in found if (r["_trace"]["outcome"] or r["_pred"]) == r["_pred"]]
    bad = [r for r in found if r not in lat or r not in llm or r not in out]
    return {"n": len(rows), "found": len(found), "lat": len(lat), "llm": len(llm), "outcome": len(out), "bad": bad}


# ---------------------------------------------------------------- pieces

EXTRA_CSS = """
main{max-width:1240px}
.sec{font-size:18px;margin:36px 0 6px;padding-top:12px;border-top:2px solid var(--border)}
.armtag{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.toc{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0}.toc a{padding:4px 10px;border:1px solid var(--border);border-radius:8px;text-decoration:none;background:var(--surface-1)}
.banner{border-radius:10px;padding:14px 16px;margin:12px 0 16px;background:var(--surface-1);border:1px solid var(--border);border-left:6px solid var(--muted-bar)}
.banner.b-bad{border-left-color:var(--critical)}.banner.b-good{border-left-color:var(--good)}.banner .big{font-size:20px;font-weight:700;color:var(--text-primary)}
.group-h{font-size:12px;color:var(--text-secondary);margin:14px 0 4px;font-weight:600}
.cmp td{vertical-align:middle}.cmp .v{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.delta{white-space:nowrap;font-variant-numeric:tabular-nums}.delta.good{color:var(--good)}.delta.bad{color:var(--critical)}.delta.flat{color:var(--text-muted)}
.filters{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 10px;font-size:12px}.filters select,.filters input{font:inherit;padding:3px 6px;border:1px solid var(--border);border-radius:6px;background:var(--surface-1);color:var(--text-primary)}
.qt td{font-size:12px}.qt td.nw{white-space:nowrap}.qt .qq{min-width:220px;max-width:340px}.path{color:var(--text-secondary);font-size:11px;min-width:180px}
.qt tr.det>td{background:var(--surface-0)}.open{font:inherit;font-size:12px;padding:2px 8px;border:1px solid var(--border);border-radius:6px;background:var(--surface-1);color:var(--series-1);cursor:pointer;white-space:nowrap}
.mx td,.mx th{text-align:center}.mx td.hl{font-weight:700}
.side{display:grid;grid-template-columns:1fr 1fr;gap:10px}.side .a{white-space:pre-wrap;color:var(--text-secondary);font-size:12px;border:1px solid var(--border);border-radius:8px;padding:6px 8px}
.tiles.sm .tile .v{font-size:20px}
"""


def f_val(v, kind: str) -> str:
    if v is None:
        return "—"
    return {"pct": f"{v * 100:.1f}%", "ms": f"{v / 1000:.1f}초", "krw": f"{v:.2f}원", "int": f"{v:,.0f}"}.get(kind, f"{v:,.1f}")


def tiles(items: list[tuple[str, str]]) -> str:
    return '<div class="tiles sm">' + "".join(f'<div class="tile"><div class="v">{esc(v)}</div><div class="l">{esc(lab)}</div></div>' for v, lab in items) + "</div>"


def grouped_counts(cats: list[str], series: list[tuple[str, str, list[float]]], fmt=lambda v: f"{v:g}") -> str:
    """Grouped horizontal bars on one shared count scale, value at each bar end; native hover tooltips."""
    bar, gap, ggap, left, width = 12, 2, 12, 200, 380
    n = len(series)
    gh = n * bar + (n - 1) * gap
    vmax = max([v for _, _, vals in series for v in vals] + [1e-9])
    h = len(cats) * (gh + ggap)
    # drawn at its pixel size (text stays 11px), shrinks only when the card is narrower
    out = [f'<svg viewBox="0 0 {left + width + 70} {h}" width="{left + width + 70}" style="max-width:100%;height:auto" role="img">']
    for i, cat in enumerate(cats):
        y0 = i * (gh + ggap)
        out.append(f'<text x="{left - 8}" y="{y0 + gh / 2 + 4}" text-anchor="end">{esc(cat)}</text>')
        for j, (name, color, vals) in enumerate(series):
            v, y = vals[i], y0 + j * (bar + gap)
            w = max(v / vmax * width, 0.5)
            out.append(f'<rect class="mark" x="{left}" y="{y}" width="{w:.1f}" height="{bar}" rx="2" fill="var({color})">'
                       f'<title>{esc(cat)} · {esc(name)}: {fmt(v)}</title></rect>'
                       f'<text class="val" x="{left + w + 4:.1f}" y="{y + bar - 1}">{fmt(v)}</text>')
    return "".join(out) + "</svg>"


def dumbbell(b, a, lo: float, hi: float) -> str:
    """base (blue) and after (orange) dots on one row scale, joined by a gray line."""
    if b is None or a is None or hi <= lo:
        return ""
    w, pad = 180, 6
    x = lambda v: pad + (v - lo) / (hi - lo) * (w - 2 * pad)  # noqa: E731
    return (f'<svg viewBox="0 0 {w} 16" width="{w}" height="16" role="img"><line x1="{pad}" y1="8" x2="{w - pad}" y2="8" stroke="var(--grid)"/>'
            f'<line x1="{x(b):.1f}" y1="8" x2="{x(a):.1f}" y2="8" stroke="var(--muted-bar)" stroke-width="2"/>'
            f'<circle class="mark" cx="{x(b):.1f}" cy="8" r="5" fill="var(--series-1)" stroke="var(--surface-1)" stroke-width="2"><title>base</title></circle>'
            f'<circle class="mark" cx="{x(a):.1f}" cy="8" r="5" fill="var(--series-2)" stroke="var(--surface-1)" stroke-width="2"><title>after</title></circle></svg>')


def delta(b, a, kind: str, better: str | None) -> str:
    """Change with an arrow and a word; status color only when the metric has a better direction."""
    if b is None or a is None:
        return '<span class="delta flat">—</span>'
    d = a - b
    if abs(d) < 1e-12:
        return '<span class="delta flat">= 같음</span>'
    txt = f"{d * 100:+.1f}%p" if kind == "pct" else f"{d / 1000:+.1f}초" if kind == "ms" else f"{d:+.2f}원" if kind == "krw" else f"{d:+,.1f}"
    rel = f" ({d / b * 100:+.0f}%)" if b and kind != "pct" else ""
    if better is None:
        return f'<span class="delta flat">{"▲" if d > 0 else "▼"} {txt}{rel}</span>'
    good = (d > 0) == (better == "up")
    return f'<span class="delta {"good" if good else "bad"}">{"▲" if d > 0 else "▼"} {txt}{rel} · {"개선" if good else "악화"}</span>'


def metric_spec(arm: dict) -> list[tuple[str, str, str, str | None, object]]:
    """(group, label, kind, better, value) for one arm; the same order for both arms."""
    s, o, j = arm["m"]["summary"], arm["ops"], arm["jops"].get("turn") or {}
    lab = ((s.get("labels") or {}).get("fields") or {}).get("outcome") or {}
    n = s["n_turns"]
    per = lambda k: (o.get(k) or 0) / o["tool_calls"] if o.get("tool_calls") else None  # noqa: E731
    return [
        ("평가 지표", "턴 통과율 (툴·상태·수치 모두 맞음)", "pct", "up", s["turn_pass"]),
        ("평가 지표", "툴 선택 정확도", "pct", "up", s["tool_selection"]),
        ("평가 지표", "파라미터 정확도", "pct", "up", s["param_accuracy"]),
        ("평가 지표", "상태(정답 표) 정확도", "pct", "up", s["state_accuracy"]),
        ("평가 지표", "최종 수치 정확도", "pct", "up", s["numeric_accuracy"]),
        ("평가 지표", "결과 유형 일치 (답함·거절·되묻기)", "pct", "up", lab.get("acc")),
        ("평가 지표", "근거 없는 숫자가 있는 턴 비율", "pct", "down", s["unsupported_final_number_turns"] / n if n else None),
        ("평가 지표", "출처가 빠진 턴 비율", "pct", "down", (s.get("missing_source_turns") or 0) / n if n else None),
        ("평가 지표", "LLM 숫자 환각 턴 비율 (T3-70)", "pct", "down", (s.get("llm_hallucination_turns") or 0) / n if n else None),
        ("평가 지표", "버려진 후보 검색이 있는 턴 비율 (T3-70)", "pct", "down", (s.get("wasted_candidate_turns") or 0) / n if n else None),
        ("운영 지표 (ops.json)", "요청당 지연 p50", "ms", "down", (o.get("latency_ms") or {}).get("p50")),
        ("운영 지표 (ops.json)", "요청당 지연 p95", "ms", "down", (o.get("latency_ms") or {}).get("p95")),
        ("운영 지표 (ops.json)", "요청당 비용", "krw", "down", (o.get("cost") or {}).get("per_request_mean")),
        ("운영 지표 (ops.json)", "요청당 토큰", "int", "down", (o.get("tokens") or {}).get("per_call_mean")),
        ("운영 지표 (ops.json)", "요청당 LLM 호출", "num", "down", per("llm_calls")),
        ("운영 지표 (ops.json)", "툴 실패율", "pct", "down", o.get("tool_failure_rate")),
        ("Jaeger 구조 지표", "턴 지연 p50 (trace)", "ms", "down", j.get("p50_ms")),
        ("Jaeger 구조 지표", "턴 지연 p95 (trace)", "ms", "down", j.get("p95_ms")),
        ("Jaeger 구조 지표", "턴당 노드 span (툴 밖, 세부 단계 포함)", "num", None, j.get("graph_steps_mean")),
        ("Jaeger 구조 지표", "턴당 툴 호출", "num", None, j.get("tool_calls_mean")),
        ("Jaeger 구조 지표", "턴당 LLM 호출 (trace)", "num", None, j.get("llm_calls_mean")),
        ("Jaeger 구조 지표", "error span이 있는 턴", "pct", "down", j.get("span_error_turn_rate")),
    ]


NODE_NOTE = ('<p class="note">턴당 평균 초 = span 시간 합 ÷ 턴 수. 중첩 span(노드 안의 LLM 호출 등)은 겹쳐 센다. '
             '<code>search ›</code> = search_tables 툴 안(실전 2), <code>stat ›</code> = summarize_stat 툴 안(실전 1)의 노드.</p>')


def node_ms(arm: dict) -> dict[str, float]:
    """ms per turn spent in each graph node / tool-internal node (time_share x mean turn latency)."""
    j = arm["jops"]
    mean = (j.get("turn") or {}).get("mean_ms") or 0
    short = lambda k: k.replace("summarize_stat › ", "stat › ").replace("search_tables › ", "search › ")  # noqa: E731
    return {short(k): v["time_share"] * mean for k, v in (j.get("node") or {}).items()}


# ---------------------------------------------------------------- arm section


def question_table(key: str, arm: dict, ui: str | None) -> str:
    rows = sorted(arm["rows"], key=lambda r: (r["passed"], r["sid"]))
    sources = sorted({r["_source"] for r in rows})
    stages = [s for s, _ in Counter(r["_stage"] for r in rows if not r["passed"]).most_common()]
    body = []
    for r in rows:
        t = r["_trace"]
        path = " → ".join(t["path"]) if t else "trace 없음"
        errs = "".join(f'<span class="chip err">{esc(e)}</span>' for e in r.get("errors") or [])
        link = f' · <a href="{esc(ui)}/trace/{esc(r.get("trace_id"))}" target="_blank">Jaeger trace</a>' if ui and r.get("trace_id") else ""
        span_err = f'<div class="tools">error span: {esc(", ".join(t["errors"]))}</div>' if t and t["errors"] else ""
        # output and waterfall in a full-width row under the question, opened by the row's button
        detail = (f'<tr class="det" hidden><td colspan="11"><div class="turn"><div class="a">{esc(r.get("answer") or "(빈 답)")}</div>'
                  f'<div>{tool_chips(r.get("calls") or [])} <span class="tools">끝난 표 {esc(r.get("state_key") or "-")} · 정답 표 {esc(r.get("expected_table") or "-")}{link}</span></div>'
                  f'{span_err}{waterfall(r.get("spans") or [])}</div></td></tr>')
        res = f'{OUTCOME_KO.get(r["_pred"], r["_pred"])} / {OUTCOME_KO.get(r["_gold"], r["_gold"])}'
        body.append(
            f'<tr data-pass="{int(r["passed"])}" data-src="{esc(r["_source"])}" data-stage="{esc(r["_stage"])}">'
            f'<td class="nw">{esc(r["sid"])}</td><td class="nw">{esc(r["_source"])}</td><td class="qq">{esc(r.get("question", ""))}</td>'
            f'<td class="nw">{"<span class=ok>✓ 통과</span>" if r["passed"] else "<span class=bad>✕ 실패</span>"}</td>'
            f'<td style="min-width:110px">{esc(r["_stage"])}</td><td class="nw">{esc(res)}</td><td>{errs or "—"}</td>'
            f'<td class="num">{r.get("latency_ms", 0) / 1000:.1f}</td><td class="num">{r.get("llm_calls", 0)}</td>'
            f'<td class="path">{esc(path)}</td><td><button class="open" type="button">출력·trace</button></td></tr>{detail}')
    opts = lambda vals: "".join(f"<option>{esc(v)}</option>" for v in vals)  # noqa: E731
    return (f'<div class="card"><h2>문항별 결과 ({len(rows)}문항, 실패 먼저)</h2>'
            '<p class="note">결과 = 예측 / 정답 결과 유형. 노드 경로는 Jaeger trace에서 에이전트 그래프 노드가 실행된 순서(노드 안의 세부 단계는 워터폴에). '
            '“출력·trace” 버튼을 누르면 아래 줄에 답 문장, 호출한 툴, 표, 워터폴(노드 파랑·툴 초록·LLM 주황, 빨간 테두리 = error span)이 나온다.</p>'
            f'<div class="filters" data-for="qt-{key}"><select data-f="pass"><option value="">판정 전체</option><option value="0">실패만</option><option value="1">통과만</option></select>'
            f'<select data-f="src"><option value="">유형 전체</option>{opts(sources)}</select>'
            f'<select data-f="stage"><option value="">실패 단계 전체</option>{opts(stages)}</select>'
            '<input data-f="q" placeholder="질문·문항 검색"></div>'
            f'<table class="qt" id="qt-{key}"><tr><th>문항</th><th>유형</th><th>질문</th><th>판정</th><th>실패 단계</th><th>결과</th>'
            '<th>오류 코드</th><th>지연(초)</th><th>LLM</th><th>노드 경로 (Jaeger)</th><th></th></tr>' + "".join(body) + "</table></div>")


def arm_section(num: str, key: str, arm: dict, ui: str | None) -> str:
    from evals.evaluators.agent import ERRORS

    color, title = ARMS[key]
    m, rows = arm["m"], arm["rows"]
    spec = metric_spec(arm)
    eval_t = [(f_val(v, k), lab) for g, lab, k, _, v in spec if g == "평가 지표"]
    ops_t = [(f_val(v, k), lab) for g, lab, k, _, v in spec if g != "평가 지표"]
    # outcome: golden x predicted
    cats = [o for o in OUTCOMES if any(r["_gold"] == o or r["_pred"] == o for r in rows)]
    cm = Counter((r["_gold"], r["_pred"]) for r in rows)
    mx = ("<table class='mx'><tr><th>정답 \\ 예측</th>" + "".join(f"<th>{OUTCOME_KO[o]}</th>" for o in cats) + "<th>합</th></tr>"
          + "".join(f"<tr><th>{OUTCOME_KO[g]}</th>" + "".join(f'<td class="{"hl" if g == p else ""}">{cm.get((g, p), 0) or ""}</td>' for p in cats)
                    + f"<td>{sum(cm.get((g, p), 0) for p in cats)}</td></tr>" for g in cats)
          + "</table><p class='note'>굵은 칸 = 결과 유형을 맞힌 문항. 대각선 밖이 많을수록 결과 유형 판단(답할지·거절할지·되물을지)이 틀린 것.</p>")
    stages = Counter(r["_stage"] for r in rows if not r["passed"]).most_common()
    stage_chart = hbars([s for s, _ in stages], [v for _, v in stages]) if stages else '<p class="note">실패 없음</p>'
    errs = Counter(e for r in rows for e in r.get("errors") or []).most_common()
    err_chart = (hbars([e for e, _ in errs], [v for _, v in errs]) + '<ul class="info">'
                 + "".join(f"<li><b>{esc(e)}</b> {v}건 — {esc(ERRORS.get(e, ''))}</li>" for e, v in errs) + "</ul>") if errs else '<p class="note">오류 없음</p>'
    nm = sorted(node_ms(arm).items(), key=lambda kv: -kv[1])[:12]
    node_chart = (grouped_counts([k for k, _ in nm], [(key, color, [v / 1000 for _, v in nm])], fmt=lambda v: f"{v:.1f}초")
                  + NODE_NOTE) if nm else '<p class="note">Jaeger 지표 없음</p>'
    cc = cross_check(rows)
    if cc["found"]:
        bad = "".join(f'<tr><td>{esc(r["sid"])}</td><td class="num">{r.get("latency_ms", 0) / 1000:.1f} / {r["_trace"]["ms"] / 1000:.1f}</td>'
                      f'<td class="num">{r.get("llm_calls", 0)} / {r["_trace"]["llm"]}</td><td>{esc(OUTCOME_KO.get(r["_pred"], r["_pred"]))} / '
                      f'{esc(OUTCOME_KO.get(r["_trace"]["outcome"], r["_trace"]["outcome"]))}</td></tr>' for r in cc["bad"][:20])
        check = (f'<table><tr><th>대조 항목</th><th>일치</th></tr><tr><td>결과 행 ↔ Jaeger trace 연결</td><td class="num">{cc["found"]} / {cc["n"]}</td></tr>'
                 f'<tr><td>지연 (10% 이내)</td><td class="num">{cc["lat"]} / {cc["found"]}</td></tr>'
                 f'<tr><td>LLM 호출 수</td><td class="num">{cc["llm"]} / {cc["found"]}</td></tr>'
                 f'<tr><td>결과 유형 (kosis.outcome)</td><td class="num">{cc["outcome"]} / {cc["found"]}</td></tr></table>'
                 + (f'<h2 style="margin-top:10px;font-size:13px">어긋난 문항 ({len(cc["bad"])}건, 앞 20)</h2><table><tr><th>문항</th><th>지연 결과/trace(초)</th>'
                    f'<th>LLM 결과/trace</th><th>결과 유형 결과/trace</th></tr>{bad}</table>' if cc["bad"] else '<p class="note ok">✓ 모든 문항이 trace와 일치</p>'))
    else:
        check = '<p class="note">Jaeger에서 이 run의 trace를 읽지 못함 (Jaeger가 꺼졌거나 재시작돼 trace가 사라짐). 지표는 jaeger_ops.json 값.</p>'
    meta = (f'run <code>{esc(m["run_id"])}</code> · git <code>{esc(m["git"][:8])}</code> · 실전 1 <code>{esc(m.get("vendor_phase1", "")[:7])}</code> · '
            f'실전 2 <code>{esc(m.get("vendor_phase2", "")[:7])}</code> · 모델 {esc(", ".join(arm["ops"].get("models") or []))} · '
            f'<a href="{key}/report.html">run report.html</a> · 원본 <a href="{key}/results.jsonl">results.jsonl</a> · '
            f'<a href="{key}/ops.json">ops.json</a> (이 폴더의 <code>{key}/</code>에 복사)')
    return "".join([
        f'<h2 class="sec" id="{key}"><span class="armtag" style="background:var({color})"></span>{num} {esc(title)} — 단일 run 결과</h2>',
        f'<div class="meta">{meta}</div>',
        '<div class="group-h">평가 지표</div>', tiles(eval_t), '<div class="group-h">운영 지표</div>', tiles(ops_t),
        f'<div class="grid2"><div class="card"><h2>결과 유형: 정답 × 예측</h2>{mx}</div>',
        f'<div class="card"><h2>실패 단계 (실패 {sum(v for _, v in stages)}문항)</h2><p class="note">실패한 턴마다 그래프 순서상 처음 무너진 단계 하나.</p>{stage_chart}</div></div>',
        f'<div class="grid2"><div class="card"><h2>오류 코드</h2><p class="note">한 턴에 여러 개가 붙을 수 있다.</p>{err_chart}</div>',
        f'<div class="card"><h2>시간이 쓰인 곳 — 노드별 턴당 초 (Jaeger)</h2>{node_chart}</div></div>',
        f'<div class="card"><h2>결과 ↔ Jaeger trace 대조</h2>{check}</div>',
        question_table(key, arm, ui),
    ])


# ---------------------------------------------------------------- comparison section


def compare_section(base: dict, after: dict, cmp: dict) -> str:
    decision = cmp.get("decision", "—")
    cls = "b-bad" if decision == "기각" else "b-good" if decision == "채택" else ""
    lo, hi = (cmp.get("ci") or [None, None])
    banner = (f'<div class="banner {cls}"><div class="big">판정: {esc(decision)}</div>'
              f'<div>문항 통과율 {cmp.get("base_pass", 0) * 100:.1f}% → {cmp.get("after_pass", 0) * 100:.1f}% '
              f'({(cmp.get("diff") or 0) * 100:+.1f}%p, 95% 구간 {lo * 100:+.1f} ~ {hi * 100:+.1f}%p) · 이김 {len(cmp.get("wins") or [])} · 짐 {len(cmp.get("losses") or [])}</div>'
              + "".join(f'<div class="note">· {esc(x)}</div>' for x in cmp.get("reasons") or [])
              + '<div class="note">구간이 0을 포함하지 않으면 차이가 확인된 것. 규칙: plans/T3-63.md · evals/README.md 11장.</div></div>') if lo is not None else ""
    # metric table
    sb, sa = metric_spec(base), metric_spec(after)
    rows, group = [], None
    for (g, lab, kind, better, vb), (_, _, _, _, va) in zip(sb, sa):
        if g != group:
            rows.append(f'<tr><th colspan="5" class="group-h">{esc(g)}</th></tr>')
            group = g
        scale_hi = 1.0 if kind == "pct" else max(x for x in (vb, va, 1e-9) if x is not None) * 1.15
        rows.append(f'<tr><td>{esc(lab)}</td><td class="v">{f_val(vb, kind)}</td><td class="v">{f_val(va, kind)}</td>'
                    f'<td>{delta(vb, va, kind, better)}</td><td>{dumbbell(vb, va, 0.0, scale_hi)}</td></tr>')
    table = (legend([("base", "--series-1"), ("after", "--series-2")])
             + '<table class="cmp"><tr><th>지표</th><th class="v">base</th><th class="v">after</th><th>변화</th><th>위치 (비율은 0~100%)</th></tr>'
             + "".join(rows) + '</table><p class="note">▲▼ = 늘었다·줄었다. 초록 “개선”·빨강 “악화”는 좋은 방향이 정해진 지표에만 붙인다. '
             '구조 지표(노드·툴·LLM 호출 수)는 좋고 나쁨이 없어 회색이다.</p>')
    # outcome mix
    cnt = lambda arm, key: Counter(r[key] for r in arm["rows"])  # noqa: E731
    cb, ca, cg = cnt(base, "_pred"), cnt(after, "_pred"), cnt(base, "_gold")
    cats = [o for o in OUTCOMES if cb[o] or ca[o] or cg[o]]
    mix = (legend([("base", "--series-1"), ("after", "--series-2"), ("정답(골든)", "--muted-bar")])
           + grouped_counts([OUTCOME_KO[o] for o in cats], [("base", "--series-1", [cb[o] for o in cats]),
                                                            ("after", "--series-2", [ca[o] for o in cats]),
                                                            ("정답", "--muted-bar", [cg[o] for o in cats])], fmt=lambda v: f"{v:.0f}문항"))
    # per type
    srcs = sorted({r["_source"] for r in base["rows"]}, key=lambda s: -sum(r["_source"] == s for r in base["rows"]))
    rate = lambda arm, s: (lambda xs: sum(r["passed"] for r in xs) / len(xs) if xs else 0)([r for r in arm["rows"] if r["_source"] == s])  # noqa: E731
    by_type = (legend([("base", "--series-1"), ("after", "--series-2")]) + '<div style="max-width:720px">'
               + hbar_groups(srcs, [("base", "--series-1", [rate(base, s) for s in srcs]), ("after", "--series-2", [rate(after, s) for s in srcs])],
                             [sum(r["_source"] == s for r in base["rows"]) for s in srcs])
               + '</div><p class="note">막대 끝 숫자 = after 통과율. 문항이 적은 유형은 1문항이 크게 움직인다.</p>')
    # transitions
    key = lambda r: (r["sid"], r.get("turn", 0))  # noqa: E731
    bm, am = {key(r): r for r in base["rows"]}, {key(r): r for r in after["rows"]}
    both = [k for k in bm if k in am]
    pp = Counter((bm[k]["passed"], am[k]["passed"]) for k in both)
    pass_mx = ("<table class='mx'><tr><th>base \\ after</th><th>통과</th><th>실패</th></tr>"
               f"<tr><th>통과</th><td>{pp[(True, True)]}</td><td class='hl bad'>{pp[(True, False)]} (짐)</td></tr>"
               f"<tr><th>실패</th><td class='hl ok'>{pp[(False, True)]} (이김)</td><td>{pp[(False, False)]}</td></tr></table>")
    oc = Counter((bm[k]["_pred"], am[k]["_pred"]) for k in both)
    ocats = [o for o in OUTCOMES if any(o in pair for pair in oc)]
    out_mx = ("<table class='mx'><tr><th>base \\ after</th>" + "".join(f"<th>{OUTCOME_KO[o]}</th>" for o in ocats) + "</tr>"
              + "".join(f"<tr><th>{OUTCOME_KO[b]}</th>" + "".join(f'<td class="{"" if b == a else "hl"}">{oc.get((b, a), 0) or ""}</td>' for a in ocats) + "</tr>" for b in ocats)
              + "</table><p class='note'>굵은 칸 = 결과 유형이 바뀐 문항 수.</p>")
    # changed questions: pass flips first, then outcome changes
    changed = sorted((k for k in both if bm[k]["passed"] != am[k]["passed"] or bm[k]["_pred"] != am[k]["_pred"]),
                     key=lambda k: (bm[k]["passed"] == am[k]["passed"], k))
    items = []
    for k in changed:
        b, a = bm[k], am[k]
        tag = ("<span class=bad>✕ 짐</span>" if b["passed"] and not a["passed"] else "<span class=ok>✓ 이김</span>" if a["passed"] and not b["passed"]
               else "결과 유형만 바뀜")
        items.append(f'<details class="conv"><summary>{tag} · {esc(b["sid"])} · {esc(b["_source"])} · '
                     f'{OUTCOME_KO.get(b["_pred"])} → {OUTCOME_KO.get(a["_pred"])} (정답 {OUTCOME_KO.get(b["_gold"])}) · {esc(b.get("question", ""))}</summary>'
                     f'<div class="turns"><div class="side"><div><b>base</b> · 실패 단계 {esc(b["_stage"])}<div class="a">{esc(b.get("answer") or "")}</div>'
                     f'<div class="path">{esc(" → ".join((b["_trace"] or {}).get("path") or []))}</div></div>'
                     f'<div><b>after</b> · 실패 단계 {esc(a["_stage"])}<div class="a">{esc(a.get("answer") or "")}</div>'
                     f'<div class="path">{esc(" → ".join((a["_trace"] or {}).get("path") or []))}</div></div></div></div></details>')
    # node time
    nb, na = node_ms(base), node_ms(after)
    names = sorted(set(nb) | set(na), key=lambda k: -max(nb.get(k, 0), na.get(k, 0)))[:14]
    nodes = (legend([("base", "--series-1"), ("after", "--series-2")])
             + grouped_counts(names, [("base", "--series-1", [nb.get(n, 0) / 1000 for n in names]),
                                      ("after", "--series-2", [na.get(n, 0) / 1000 for n in names])], fmt=lambda v: f"{v:.1f}초")
             + NODE_NOTE + '<p class="note">한쪽에만 있는 노드는 그래프 구조가 달라서다. after는 검색 후보 몫(retrieve·fuse·rerank1)을 '
                          'search_tables 툴 밖 candidates 노드에서 미리 돌려(T3-60), 1차 리랭커가 base의 <code>search › rerank1</code> 대신 '
                          '<code>rerank1</code>로 나온다.</p>') if names else ""
    return "".join([
        '<h2 class="sec" id="compare">③ before → after 비교</h2>', banner,
        f'<div class="card"><h2>지표 한눈에</h2>{table}</div>',
        f'<div class="grid2"><div class="card"><h2>결과 유형 분포 (정답과 함께)</h2>{mix}</div>',
        f'<div class="card"><h2>문항 전이</h2><p class="note">같은 문항의 base → after.</p>{pass_mx}<div style="height:10px"></div>{out_mx}</div></div>',
        f'<div class="card"><h2>질문 유형별 통과율</h2>{by_type}</div>',
        f'<div class="card"><h2>시간이 쓰인 곳 — 노드별 턴당 초 (Jaeger)</h2>{nodes}</div>',
        f'<h2 style="margin-top:12px">바뀐 문항 ({len(changed)}건: 판정이 바뀐 문항 먼저, 그다음 결과 유형만 바뀐 문항)</h2>', *items,
    ])


SCRIPT = """
<script>
document.querySelectorAll('.filters').forEach(function(bar){
  var table=document.getElementById(bar.dataset.for);
  function apply(){
    var f={}; bar.querySelectorAll('[data-f]').forEach(function(el){f[el.dataset.f]=el.value.trim().toLowerCase();});
    table.querySelectorAll('tr[data-pass]').forEach(function(tr){
      var ok=(!f.pass||tr.dataset.pass===f.pass)&&(!f.src||tr.dataset.src.toLowerCase()===f.src)&&(!f.stage||tr.dataset.stage.toLowerCase()===f.stage)
        &&(!f.q||tr.textContent.toLowerCase().indexOf(f.q)>=0);
      tr.style.display=ok?'':'none';
      var det=tr.nextElementSibling; if(!ok&&det&&det.classList.contains('det')) det.hidden=true;
    });
  }
  bar.addEventListener('input',apply); bar.addEventListener('change',apply);
});
document.addEventListener('click',function(e){
  if(!e.target.classList.contains('open')) return;
  var det=e.target.closest('tr').nextElementSibling; det.hidden=!det.hidden;
  e.target.textContent=det.hidden?'출력·trace':'닫기';
});
</script>
"""


def render(base: dict, after: dict, cmp: dict, cdir: Path, ui: str | None) -> str:
    bm, am = base["m"], after["m"]
    n = bm["summary"]["n_turns"]
    jaeger_note = ("Jaeger trace와 문항 단위로 대조함" if base["jaeger"] and after["jaeger"]
                   else "Jaeger trace를 읽지 못해 대조 없이 jaeger_ops.json 값만 씀")
    head = (f'<h1>e2e 전→후 비교 · {esc(bm["stage"].rsplit("-e2e-", 1)[0])}</h1>'
            f'<div class="meta">base <code>{esc(bm["git"][:8])}</code> → after <code>{esc(am["git"][:8])}</code> · 문항 {n}개 · '
            f'골든 {esc(bm["golden"]["sha256"][:12])} · {jaeger_note} · 비교 폴더 {esc(cdir.name)}</div>'
            '<div class="card guide"><h2>읽는 순서</h2><ul>'
            '<li>①② 각 arm의 단일 run 결과: 평가 지표 → 운영 지표 → 결과 유형·실패 단계·오류 → 노드별 시간 → trace 대조 → 문항별 표(필터·검색, 펼치면 출력과 워터폴).</li>'
            '<li>③ 비교: 판정 → 지표 한눈에(변화와 방향) → 결과 유형 분포 → 문항 전이 → 유형별 통과율 → 노드 시간 → 바뀐 문항(두 답 나란히).</li>'
            '<li>턴 통과 = 툴 선택·인자·끝난 표·수치가 모두 맞은 턴. 엄격한 기준이라 절대값보다 두 arm의 차이를 본다.</li></ul></div>'
            '<div class="toc"><a href="#base">① base</a><a href="#after">② after</a><a href="#compare">③ 비교</a></div>')
    body = arm_section("①", "base", base, ui) + arm_section("②", "after", after, ui) + compare_section(base, after, cmp)
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>전→후 비교 · {esc(cdir.name)}</title><style>{CSS}{EXTRA_CSS}</style></head>'
            f'<body><div class="viz-root"><main>{head}{body}</main></div>{SCRIPT}</body></html>')


RUN_FILES = ("results.jsonl", "ops.json", "jaeger_ops.json", "manifest.json", "report.md", "report.html")


def bundle(cdir: Path, arms: dict[str, dict]) -> None:
    """Make the compare folder self-contained: each arm's run files under <compare>/<arm>/, plus
    ops.json (both arms' ops.json and Jaeger turn metrics) and metrics.json (every metric of the page, base vs after)."""
    import shutil

    for key, arm in arms.items():
        (cdir / key).mkdir(exist_ok=True)
        for name in RUN_FILES:
            if (arm["run"] / name).exists():
                shutil.copy2(arm["run"] / name, cdir / key / name)
    ops = {key: {"run": arm["run"].name, "ops": arm["ops"], "jaeger_turn": (arm["jops"] or {}).get("turn")} for key, arm in arms.items()}
    (cdir / "ops.json").write_text(json.dumps(ops, ensure_ascii=False, indent=2), encoding="utf-8")
    specs = {key: metric_spec(arm) for key, arm in arms.items()}
    rows = []
    for (group, label, kind, better, vb), (*_, va) in zip(specs["base"], specs["after"]):
        rows.append({"group": group, "metric": label, "kind": kind, "better": better, "base": vb, "after": va,
                     "change": None if vb is None or va is None else va - vb})
    (cdir / "metrics.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def write(base_run: Path, after_run: Path, cdir: Path, ui: str | None) -> Path:
    base, after = load_arm(base_run, ui), load_arm(after_run, ui)
    cmp = json.loads((cdir / "compare.json").read_text(encoding="utf-8")) if (cdir / "compare.json").exists() else {}
    bundle(cdir, {"base": base, "after": after})
    out = cdir / "report.html"
    out.write_text(render(base, after, cmp, cdir, ui), encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="before -> after e2e report.html, checked against Jaeger")
    ap.add_argument("--base", type=Path, required=True)
    ap.add_argument("--after", type=Path, required=True)
    ap.add_argument("--compare", type=Path, required=True, help="the evals.compare folder (compare.json); report.html goes here")
    ap.add_argument("--jaeger-ui", default="http://127.0.0.1:16686", help="'' = no Jaeger cross-check")
    args = ap.parse_args(argv)
    print("->", write(args.base.resolve(), args.after.resolve(), args.compare.resolve(), args.jaeger_ui.rstrip("/") or None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
