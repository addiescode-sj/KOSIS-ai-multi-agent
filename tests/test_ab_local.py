from collections import Counter

from evals.ab_local import quotas, sample_diverse, trace_ops


def _row(sid, source, key, refuse=False):
    return {"sid": sid, "source": source, "turns": [{"question": sid, "expect": {"table_key": key, "refuse": refuse, "calc_qid": sid}}]}


def test_quotas_cover_every_source_and_sum_to_n():
    q = quotas({"a": 24, "b": 21, "c": 2, "d": 1}, 10)
    assert sum(q.values()) == 10 and min(q.values()) >= 1 and q["d"] == 1


def test_sample_spreads_over_surveys_and_keeps_every_source():
    # source "a": three tables of survey S1 and one of S2; a 2-pick quota should take both surveys
    rows = [_row("a1", "a", "101_T1"), _row("a2", "a", "101_T2"), _row("a3", "a", "101_T3"), _row("a4", "a", "110_T4"),
            _row("b1", "b", "101_T1", refuse=True), _row("b2", "b", "101_T5")]
    survey = {"101_T1": "S1", "101_T2": "S1", "101_T3": "S1", "110_T4": "S2", "101_T5": "S1"}
    picked = sample_diverse(rows, 3, survey, multi_qids=set(), seed=0)
    assert Counter(d["source"] for d in picked) == {"a": 2, "b": 1}
    assert "a4" in {d["sid"] for d in picked}   # the only S2 table is never left out
    assert sample_diverse(rows, 3, survey, set(), seed=0) == picked   # deterministic


def test_trace_ops_kinds_nodes_inside_tools_and_tokens():
    def s(i, name, dur, parent=None, tags=()):
        return {"spanID": i, "operationName": name, "duration": dur * 1000, "tags": [{"key": k, "value": v} for k, v in tags],
                "references": [{"refType": "CHILD_OF", "spanID": parent}] if parent else []}

    ops = trace_ops([{"traceID": "t", "spans": [
        s("r", "invoke_agent", 100, tags=[("kosis.outcome", "answered")]), s("n", "understand", 30, "r"),
        s("c", "chat qwen", 20, "n", [("gen_ai.operation.name", "chat"), ("gen_ai.request.model", "qwen"), ("gen_ai.usage.input_tokens", 7)]),
        s("t", "execute_tool search_tables", 60, "r"), s("k", "rerank2", 40, "t", [("otel.status_code", "ERROR")])]},
        {"traceID": "q", "spans": [s("e", "eval.question", 1)]}])   # a link-only trace is no turn
    assert ops["turn"]["n"] == 1 and ops["turn"]["graph_steps_mean"] == 1 and ops["turn"]["input_tokens_mean"] == 7
    assert set(ops["node"]) == {"understand", "search_tables › rerank2"}
    assert ops["node"]["search_tables › rerank2"]["error_rate"] == 1 and ops["tool"]["search_tables"]["p50_ms"] == 60
    assert ops["llm"]["qwen"]["calls"] == 1 and ops["turn"]["outcomes"] == {"answered": 1}


def test_failure_stage_first_matching_rule_and_node_path_top_level_only():
    from evals.ab_report import stage_of, trace_summary

    row = lambda errors, pred, gold, passed=False: {"passed": passed, "errors": errors, "_pred": pred, "_gold": gold}  # noqa: E731
    assert stage_of(row(["missing_call", "false_refusal"], "clarify", "answered")) == "질의 이해 · 불필요한 되묻기"
    assert stage_of(row(["missing_call", "wrong_args"], "answered", "answered")) == "도구 호출"
    assert stage_of(row(["wrong_numbers"], "answered", "answered")) == "계산 (실전 1)"
    assert stage_of(row([], "answered", "answered", passed=True)) == "—"

    def s(i, name, start, parent=None, tags=()):
        return {"spanID": i, "operationName": name, "startTime": start, "duration": 1000, "tags": [{"key": k, "value": v} for k, v in tags],
                "references": [{"refType": "CHILD_OF", "spanID": parent}] if parent else []}

    t = trace_summary({"spans": [s("r", "invoke_agent", 0, tags=[("kosis.outcome", "answered")]), s("u", "understand", 1, "r"),
                                 s("p", "parse", 2, "u"), s("c", "chat q", 3, "u", [("gen_ai.operation.name", "chat")]),
                                 s("x", "search", 4, "r"), s("t", "execute_tool search_tables", 5, "x"), s("k", "rerank2", 6, "t"),
                                 s("f", "finalize", 7, "r")]})
    assert t["path"] == ["understand", "search", "finalize"] and t["llm"] == 1 and t["outcome"] == "answered"


def test_bundle_copies_each_arms_run_files_and_writes_side_by_side_ops(tmp_path):
    import json as _json

    from evals.ab_report import bundle

    def arm(name, pass_rate, cost):
        run = tmp_path / name
        run.mkdir()
        for f in ("results.jsonl", "ops.json", "manifest.json"):
            (run / f).write_text("{}\n")
        summary = {"n_turns": 2, "turn_pass": pass_rate, "tool_selection": 1, "param_accuracy": 1, "state_accuracy": 1,
                   "numeric_accuracy": 1, "unsupported_final_number_turns": 0, "missing_source_turns": 0}
        return {"run": run, "m": {"summary": summary}, "ops": {"tool_calls": 2, "llm_calls": 4, "cost": {"per_request_mean": cost}},
                "jops": {"turn": {"p50_ms": 10.0}}}

    cdir = tmp_path / "compare-x"
    cdir.mkdir()
    bundle(cdir, {"base": arm("b", 0.1, 1.0), "after": arm("a", 0.2, 0.5)})
    assert sorted(p.name for p in (cdir / "base").iterdir()) == ["manifest.json", "ops.json", "results.jsonl"]
    ops = _json.loads((cdir / "ops.json").read_text())
    assert ops["base"]["run"] == "b" and ops["after"]["jaeger_turn"] == {"p50_ms": 10.0}
    rows = {r["metric"]: r for r in _json.loads((cdir / "metrics.json").read_text())}
    assert abs(rows["턴 통과율 (툴·상태·수치 모두 맞음)"]["change"] - 0.1) < 1e-9 and rows["요청당 비용"]["change"] == -0.5


def test_manifest_stage2_record_is_none_when_stage2_is_off():
    from evals.run_eval import stage2_record

    env = {"STAGE2_MODEL": "RedHatAI/Qwen3.8-27B-INT4", "STAGE2_BASE_URL": "http://127.0.0.1:18000/v1"}
    assert stage2_record({**env, "STAGE2": "none"}) is None and stage2_record(env) is None   # unset = phase 2 default none
    record = {"stage2": "gpt", "model": "RedHatAI/Qwen3.8-27B-INT4", "base_url": "http://127.0.0.1:18000/v1",
              "max_tokens": None}
    assert stage2_record({**env, "STAGE2": "gpt", "STAGE2_PROMPT": "V4M"}) == {**record, "prompt": "v4m"}


def test_manifest_stage2_record_names_the_prompt_in_use_and_what_it_sets_by_itself():
    from backend.app.config import DEFAULT_STAGE2_PROMPT
    from evals.run_eval import stage2_record

    env = {"STAGE2": "gpt", "STAGE2_MODEL": "m", "STAGE2_BASE_URL": "http://127.0.0.1:18000/v1"}
    assert stage2_record(env)["prompt"] == DEFAULT_STAGE2_PROMPT == stage2_record({**env, "STAGE2_PROMPT": ""})["prompt"]
    v6m = {**env, "STAGE2_PROMPT": "v6m"}
    assert stage2_record(v6m)["effective"] == {"reasoning": "off", "max_tokens": 1024}
    assert stage2_record(v6m)["max_tokens"] is None and "reasoning" not in stage2_record(v6m)  # what the user set
    assert stage2_record({**v6m, "STAGE2_MAX_TOKENS": "700"})["effective"] == {"reasoning": "off"}
    given = stage2_record({**v6m, "STAGE2_REASONING": "low", "STAGE2_MAX_TOKENS": "8192"})
    assert given["reasoning"] == "low" and given["max_tokens"] == "8192" and "effective" not in given
    assert "effective" not in stage2_record({**v6m, "STAGE2_REASONING": "low"})  # thinking: the cap is not v6m's
    assert stage2_record({"STAGE2": "hcx", "STAGE2_PROMPT": "v6m"})["effective"] == {"max_tokens": 1024}
    assert "effective" not in stage2_record({"STAGE2": "clova", "STAGE2_PROMPT": "v6m"})
