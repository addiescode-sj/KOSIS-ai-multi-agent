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
