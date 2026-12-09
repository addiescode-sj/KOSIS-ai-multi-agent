"""backend/app/config.py: the shell environment -> phase 2 IndexSpec / SearchOptions and phase 1 LLMConfig."""

from pathlib import Path

import pytest

from backend.app import config
from kosis_rag.schemas.resources import DEFAULT_DATABASE_URL

NAMES = ("KOSIS_WORKSPACE", "DATABASE_URL", "VECTOR_COLLECTION", "TEXT_FORMAT", "EMBED_CKPT",
         "RERANK_CKPT", "RERANK_MODE", "STAGE2", "COND_FILTER", "ANSWER_K", "HQ_BUILD", "HQ_WEIGHT", "HQ_BM25",
         "HCX_API_KEY", "HCX_THINKING", "OPENAI_API_KEY", "STAT_PROVIDER", "STAT_MODEL", "STAT_RETRY_INTERVAL",
         "STAGE2_MODEL", "STAGE2_BASE_URL", "STAGE2_API_KEY", "STAGE2_MAX_TOKENS", "COND_SCOPE",
         "STAGE2_PROMPT", "BM25_WEIGHT", "STAT_CONFIDENCE", "STAT_FALLBACK", "STAT_PLAN_LAYOUT", "STAT_PLAN_MODEL",
         "STAT_GROUP_SUM", "STAT_FILL_LOG", "STAT_TODAY", "STAT_RANK_TOTALS",
         "STAT_COND_FILL", "STAT_ASK_KIND", "STAT_JSON_PLAN", "STAT_JSON_CHECKS", "STAT_PLAN_CHECK", "STAT_TABLE_REWRITE", "STAT_CONF_GATE", "STAT_MULTI_NAMES", "STAT_MULTI_MODE", "STAT_SINGLE_MODE", "STAT_ASK_SHAPE", "STAT_REGION_SHORT", "STAT_PERIOD_CAP",
         "STAT_RANK_N", "STAT_ANSWER_PICK", "AGENT_REGION_CHECK", "AGENT_CALC_CHECK",
         "STAT_CHECK_LOG", "STAT_YEAR_WIDE", "STAT_PROJ_NOTE", "STAT_CHECK_FAIL", "STAT_CHECK_ASKED", "STAT_SUBTOTAL_FIX",  # T3-120
         "STAT_CHECK_CLAIMS", "STAT_RATIO_DIR", "STAT_RATE_GATE")  # T3-128, T3-129, T3-130


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KOSIS_WORKSPACE", str(tmp_path))
    return monkeypatch


def test_defaults_are_phase2_defaults_with_data_under_the_workspace(env, tmp_path):
    from kosis_rag.schemas.resources import SearchOptions

    cfg = config.agent_config()
    # unset variables = phase 2 defaults (stage 2 off, answer_k 5, ...) but one: the stage 2 prompt is v6m here (T3-81)
    assert cfg.options.stage2_prompt == config.DEFAULT_STAGE2_PROMPT == "v6m" != SearchOptions().stage2_prompt
    assert cfg.options == SearchOptions().model_copy(update={"stage2_prompt": config.DEFAULT_STAGE2_PROMPT})
    assert cfg.spec.tables == tmp_path / "data" / "tables.jsonl"
    assert cfg.spec.sigungu == tmp_path / "data" / "sigungu.json"
    assert cfg.spec.hq_root == tmp_path / "data" / "hq" and cfg.spec.hq_build is None
    assert (cfg.spec.vector_store.url, cfg.spec.vector_store.collection) == (DEFAULT_DATABASE_URL, None)
    assert cfg.stage2_llm is None and cfg.stat_retry_interval == 0.0


def test_shell_values_reach_the_settings(env):
    env.setenv("VECTOR_COLLECTION", "kosis_a_bgeft_x")
    env.setenv("DATABASE_URL", "postgresql+psycopg://kosis:kosis@db:5433/kosis")
    env.setenv("EMBED_CKPT", "data/models/e.pt")
    env.setenv("RERANK_CKPT", "data/models/r.pt")
    env.setenv("COND_FILTER", "off")
    env.setenv("STAGE2", "hcx")
    env.setenv("HCX_API_KEY", "nv-test-key")
    env.setenv("STAT_RETRY_INTERVAL", "5")
    cfg = config.agent_config()
    assert cfg.spec.vector_store.collection == "kosis_a_bgeft_x"
    assert cfg.spec.vector_store.url == "postgresql+psycopg://kosis:kosis@db:5433/kosis"
    assert cfg.spec.embed_ckpt == "data/models/e.pt" and cfg.spec.rerank_ckpt == "data/models/r.pt"
    assert cfg.options.cond_filter is False and cfg.options.stage2 == "hcx"
    assert cfg.stage2_llm is not None and cfg.stat_retry_interval == 5.0


def test_phase1_llm_is_the_baseline_model_and_hides_its_key(env):
    env.setenv("HCX_API_KEY", "nv-test-key")
    llm = config.stat_llm()
    assert (llm.provider, llm.model, llm.temperature, llm.max_tokens) == ("hcx", "HCX-DASH-002", 0.0, 1024)
    assert llm.api_key.get_secret_value() == "nv-test-key" and "nv-test-key" not in repr(llm)


def test_phase1_mock_needs_no_key(env):
    env.setenv("STAT_PROVIDER", "mock")
    env.setenv("HCX_API_KEY", "nv-test-key")
    llm = config.stat_llm()
    assert llm.provider == "mock" and llm.api_key is None and llm.require_key() is None
    assert llm.model == "HCX-DASH-002"  # as the mock baseline run recorded it


def test_phase1_light_writes_the_sentence_on_the_light_qwen_with_thinking_off(env):
    """T3-115: STAT_PROVIDER=light = the light Qwen (AGENT_*) for the answer sentence, thinking off on every request;
    planning must keep its own model (STAT_PLAN_MODEL), so light without it is an error."""
    from kosis_agent.services.openai_stat import LIGHT_PROVIDER, OpenAILightClient

    for name in ("AGENT_MODEL", "AGENT_BASE_URL", "AGENT_API_KEY"):
        env.delenv(name, raising=False)
    env.setenv("STAT_PROVIDER", "light")
    with pytest.raises(ValueError, match="AGENT_MODEL"):
        config.stat_llm()
    env.setenv("AGENT_MODEL", "qwen3-8b")
    env.setenv("AGENT_BASE_URL", "http://10.0.0.9:8004/v1")
    with pytest.raises(ValueError, match="STAT_PLAN_MODEL"):
        config.stat_llm()
    env.setenv("STAT_PLAN_MODEL", "stage2")
    env.setenv("STAGE2_API_KEY", "vllm-key")
    env.setenv("STAT_MODEL", "HCX-DASH-002")  # 12/7 review: an HCX model name left set must not reach the Qwen server
    llm = config.stat_llm()
    assert (llm.provider, llm.model, llm.base_url) == (LIGHT_PROVIDER, "qwen3-8b", "http://10.0.0.9:8004/v1")
    assert llm.api_key.get_secret_value() == "vllm-key"  # no AGENT_API_KEY: the same vLLM key
    client = OpenAILightClient(llm)
    thinking = {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}
    assert client.extra == thinking and client.limited(200).extra == thinking


def test_multiturn_reader_and_judge_default_to_the_27b(env, monkeypatch):
    """T3-95: the follow-up reader (llm mode, no rules first), the multi-query splitter and the understand judge all run
    on the stage 2 server's 27B with thinking off; AGENT_MODEL / AGENT_BASE_URL (the old 8B judge) are ignored."""
    for name in ("INTERPRETER_MODEL", "INTERPRETER", "AGENT_STEPS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("STAGE2_MODEL", "qwen-27b")
    monkeypatch.setenv("STAGE2_BASE_URL", "http://10.0.0.9:8000/v1")
    monkeypatch.setenv("AGENT_MODEL", "qwen3-8b")
    monkeypatch.setenv("AGENT_BASE_URL", "http://10.0.0.9:8004/v1")
    cfg = config.agent_config()
    assert (cfg.interpreter, cfg.interpreter_model) == ("llm", "stage2") and cfg.stat_llm.provider == "hcx"
    assert config.interpreter_chat_model(cfg).model_name == "qwen-27b"
    assert config.splitter_llm(cfg) is not None
    judge = config.agent_judge().chat_model
    assert judge.model_name == "qwen-27b" and str(judge.openai_api_base).startswith("http://10.0.0.9:8000/v1")
    assert judge.extra_body == {"chat_template_kwargs": {"enable_thinking": False}}
    monkeypatch.setenv("AGENT_STEPS", "off")
    assert config.agent_judge() is None


def test_interpreter_model_stage2_uses_the_stage2_server(env, monkeypatch):
    """INTERPRETER_MODEL=stage2: the follow-up reader and the splitter call the STAGE2_* server (self-hosted Qwen);
    without STAGE2_MODEL / STAGE2_BASE_URL there is no LLM step (rules), and "rules" never builds one."""
    monkeypatch.setenv("INTERPRETER_MODEL", "stage2")
    monkeypatch.delenv("INTERPRETER", raising=False)
    assert config.interpreter_chat_model(config.agent_config()) is None
    monkeypatch.setenv("STAGE2_MODEL", "qwen-test")
    monkeypatch.setenv("STAGE2_BASE_URL", "http://10.0.0.9:8000/v1")
    cfg = config.agent_config()
    model = config.interpreter_chat_model(cfg)
    assert model.model_name == "qwen-test" and str(model.openai_api_base).startswith("http://10.0.0.9:8000/v1")
    assert config.interpreter_llm(cfg) is not None and config.splitter_llm(cfg) is not None
    monkeypatch.setenv("INTERPRETER", "rules")
    assert config.interpreter_chat_model(config.agent_config()) is None


def test_stage2_model_server_and_key_have_their_own_variables(env):
    """T3-33 (phase 2 PR #48): STAGE2_MODEL / STAGE2_BASE_URL / STAGE2_API_KEY pick stage 2's model, server and key;
    unset, the phase 2 defaults and the STAGE2 name's usual key. The eval config is the same function."""
    from evals import config as eval_config

    env.setenv("OPENAI_API_KEY", "sk-openai")
    plain = config.stage2_llm("gpt")
    assert (plain.model, plain.base_url, plain.api_key.get_secret_value()) == ("gpt-4o-mini", None, "sk-openai")
    env.setenv("STAGE2_MODEL", "google/gemma-4-31B-it-qat-w4a16-ct")
    env.setenv("STAGE2_BASE_URL", "http://stage2.local:8000/v1")
    env.setenv("STAGE2_API_KEY", "stage2-key")
    for llm in (config.stage2_llm("gpt"), eval_config.stage2_llm("gpt")):
        assert (llm.provider, llm.model, llm.base_url) == ("openai", "google/gemma-4-31B-it-qat-w4a16-ct",
                                                           "http://stage2.local:8000/v1")
        assert llm.api_key.get_secret_value() == "stage2-key"
    env.delenv("STAGE2_API_KEY")  # no stage 2 key: the STAGE2 name's usual key
    assert config.stage2_llm("gpt").api_key.get_secret_value() == "sk-openai"
    assert config.stage2_llm("none") is None


def test_stage2_max_tokens_caps_the_stage2_output(env):
    """STAGE2_MAX_TOKENS: unset keeps phase 2's cap; set, it replaces it (a thinking model needs room)."""
    env.setenv("OPENAI_API_KEY", "sk-openai")
    default = config.stage2_llm("gpt").max_tokens
    env.setenv("STAGE2_MAX_TOKENS", "16384")
    assert config.stage2_llm("gpt").max_tokens == 16384 != default


def test_cond_scope_reaches_the_service_search_options(env):
    """COND_SCOPE=years gives build_agent() the KOS-192 setting; unset keeps phase 2's default (all)."""
    assert config.agent_config().options.cond_scope == "all"
    env.setenv("COND_SCOPE", "Years")
    assert config.agent_config().options.cond_scope == "years"


def test_stage2_prompt_v4m_is_phase_2s_together_option(env):
    """T3-61: STAGE2_PROMPT=v4m reaches phase 2 SearchOptions.stage2_prompt (T2-47) in the service and in evals;
    unset = v6m (T3-81); v4 is still there when asked for."""
    from evals import config as eval_config

    assert config.agent_config().options.stage2_prompt == "v6m" == eval_config.search_config()[1].stage2_prompt
    env.setenv("STAGE2_PROMPT", "v4")
    assert config.agent_config().options.stage2_prompt == "v4" == eval_config.search_config()[1].stage2_prompt
    env.setenv("STAGE2_PROMPT", "V4M")
    assert config.agent_config().options.stage2_prompt == "v4m" == eval_config.search_config()[1].stage2_prompt


def test_evals_read_bm25_weight_like_the_service(env):
    """T3-61: evals search_config reads BM25_WEIGHT as backend/app/config.py does; unset = 1.0 (phase 2 default)."""
    from evals import config as eval_config

    assert eval_config.search_config()[1].bm25_weight == 1.0 == config.agent_config().options.bm25_weight
    env.setenv("BM25_WEIGHT", "0")
    assert eval_config.search_config()[1].bm25_weight == 0.0 == config.agent_config().options.bm25_weight


def test_agent_prefetch_defaults_on_and_turns_off(env):
    env.delenv("AGENT_PREFETCH", raising=False)
    assert config.agent_prefetch() is True
    env.setenv("AGENT_PREFETCH", "0")
    assert config.agent_prefetch() is False
    env.setenv("AGENT_PREFETCH", "maybe")
    with pytest.raises(ValueError):
        config.agent_prefetch()


def test_agent_rewrite_defaults_off_and_reads_the_mode(env):
    """T3-72: AGENT_REWRITE off | search | calc | both. Off (the default) builds no rewriter."""
    env.delenv("AGENT_REWRITE", raising=False)
    assert config.agent_rewrite() == "off" and config.agent_rewriter() is None
    env.setenv("AGENT_REWRITE", "Both")
    assert config.agent_rewrite() == "both"
    env.setenv("AGENT_REWRITE", "always")
    with pytest.raises(ValueError):
        config.agent_rewrite()


def test_agent_rewrite_calc_runs_off_with_a_warning(env):
    """T3-113: the calculation sentence is gone; AGENT_REWRITE=calc runs off and says so."""
    env.setenv("AGENT_REWRITE", "calc")
    with pytest.warns(UserWarning, match="T3-113"):
        assert config.agent_rewrite() == "off"


def test_agent_understand_defaults_split_and_warns_when_joint_cannot_run(env):
    """T3-108: AGENT_UNDERSTAND split | joint. joint without the step judge or INTERPRETER=llm runs split (a warning)."""
    env.delenv("AGENT_UNDERSTAND", raising=False)
    assert config.agent_understand() == "split"
    env.setenv("AGENT_UNDERSTAND", "Joint")
    env.setenv("AGENT_STEPS", "b")
    env.setenv("INTERPRETER", "llm")
    assert config.agent_understand() == "joint"
    env.setenv("INTERPRETER", "rules")
    with pytest.warns(UserWarning):
        assert config.agent_understand() == "joint"
    env.setenv("AGENT_UNDERSTAND", "both")
    with pytest.raises(ValueError):
        config.agent_understand()


def test_answer_check_switches_default_off(env):
    """T3-109: AGENT_REGION_CHECK off | on, AGENT_CALC_CHECK off | on (= count, streak) | a comma list of kinds."""
    assert config.agent_region_check() is False and config.agent_calc_check() == ()
    env.setenv("AGENT_REGION_CHECK", "ON")
    env.setenv("AGENT_CALC_CHECK", "on")
    assert config.agent_region_check() is True and config.agent_calc_check() == ("count", "streak")
    env.setenv("AGENT_CALC_CHECK", "count, ratio")
    assert config.agent_calc_check() == ("count", "ratio")
    env.setenv("AGENT_CALC_CHECK", "count,median")
    with pytest.raises(ValueError):
        config.agent_calc_check()
    env.setenv("AGENT_REGION_CHECK", "yes")
    with pytest.raises(ValueError):
        config.agent_region_check()


def test_stat_rank_n_is_passed_only_when_on(env):
    """T3-109 S2b: STAT_RANK_N unset or off adds nothing (a phase 1 pin without PlanPolicy.rank_n still loads); on
    reaches PlanPolicy.rank_n once phase 1 has it (plans/T3-109-phase1.patch)."""
    from kosis_chat.schemas.resources import PlanPolicy

    assert config.stat_policy() is None
    env.setenv("STAT_RANK_N", "off")
    assert config.stat_policy() is None
    env.setenv("STAT_RANK_N", "on")
    if "rank_n" not in PlanPolicy.model_fields:
        pytest.skip("phase 1 pin without the T3-109 patch")
    assert config.stat_policy().rank_n == "on"


def test_stat_today_is_a_date_today_or_nothing(env):
    """T3-82: STAT_TODAY unset or empty = None (phase 1 is called as before); a date; the day it is read."""
    from datetime import date

    from evals.run_eval import stat_policy_record

    for value in (None, "", "  "):
        if value is not None:
            env.setenv("STAT_TODAY", value)
        assert config.stat_today() is None and config.stat_policy() is None
    env.setenv("STAT_TODAY", "2026-12-01")
    assert config.stat_policy().today == date(2026, 12, 1) and config.stat_policy().record()["today"] == "2026-12-01"
    ran = date.today().isoformat()  # what the agent's own steps count from, beside the date given to phase 1
    assert stat_policy_record({"STAT_TODAY": "2026-12-01"}) == {"stat_today": "2026-12-01", "agent_today": ran}
    assert stat_policy_record({"STAT_TODAY": "  "}) is None
    assert "agent_today" not in stat_policy_record({"STAT_GROUP_SUM": "on"})
    env.setenv("STAT_TODAY", "Today")
    assert config.stat_today() == date.today()
    assert stat_policy_record({"STAT_TODAY": "Today"}) == {"stat_today": ran, "agent_today": ran}
    env.setenv("STAT_TODAY", "2026-13-01")
    with pytest.raises(ValueError, match="STAT_TODAY"):
        config.stat_policy()


@pytest.mark.parametrize("name, field, value", [
    ("STAT_GROUP_SUM", "group_sum", "on"),
    ("STAT_FILL_LOG", "fill_log", "on"), ("STAT_RANK_TOTALS", "rank_totals", "on"),
    ("STAT_COND_FILL", "cond_fill", "values"), ("STAT_COND_FILL", "cond_fill", "full"),
    ("STAT_ASK_KIND", "ask_kind", "label"), ("STAT_ASK_KIND", "ask_kind", "full"),
    ("STAT_JSON_PLAN", "json_plan", "shadow"), ("STAT_JSON_PLAN", "json_plan", "fallback"),
    ("STAT_JSON_PLAN", "json_plan", "first"), ("STAT_JSON_CHECKS", "json_checks", "off"),
    ("STAT_PLAN_CHECK", "plan_check", "on"), ("STAT_PLAN_CHECK", "plan_check", "shadow"),
    ("STAT_ANSWER_PICK", "answer_pick", "on"), ("STAT_ANSWER_PICK", "answer_pick", "shadow"),  # T3-117
    ("STAT_TABLE_REWRITE", "table_rewrite", "always"), ("STAT_TABLE_REWRITE", "table_rewrite", "on"),
    ("STAT_CONF_GATE", "conf_gate", "on"),
    ("STAT_MULTI_NAMES", "multi_names", "on"),
    ("STAT_MULTI_MODE", "multi_mode", "per_table"),
    ("STAT_SINGLE_MODE", "single_mode", "chain"),
    ("STAT_ASK_SHAPE", "ask_shape", "on"),
    ("STAT_REGION_SHORT", "region_short", "on"),
    ("STAT_PERIOD_CAP", "period_cap", "on"),
    # T3-120 (needs vendor/phase1 with PlanPolicy.check_log ... check_asked)
    ("STAT_CHECK_LOG", "check_log", "on"), ("STAT_YEAR_WIDE", "year_wide", "on"), ("STAT_PROJ_NOTE", "proj_note", "on"),
    ("STAT_CHECK_FAIL", "check_fail", "on"), ("STAT_CHECK_FAIL", "check_fail", "shadow"),
    ("STAT_CHECK_ASKED", "check_asked", "on"), ("STAT_CHECK_ASKED", "check_asked", "shadow"),
    ("STAT_SUBTOTAL_FIX", "subtotal_fix", "on"),
    # T3-128 / T3-129 / T3-130 (needs vendor/phase1 with PlanPolicy.check_claims, ratio_dir, rate_gate)
    ("STAT_CHECK_CLAIMS", "check_claims", "on"), ("STAT_RATIO_DIR", "ratio_dir", "level"),
    ("STAT_RATE_GATE", "rate_gate", "on"),
])
def test_stat_policy_reads_the_fill_switches(env, name, field, value):
    """T3-79: every switch unset = None (phase 1 is called as before); one set changes that field alone, and the
    manifest keeps it."""
    from evals.run_eval import stat_policy_record

    assert config.stat_policy() is None
    env.setenv(name, value.upper())
    policy = config.stat_policy()
    assert getattr(policy, field) == value and policy.record()[field] == value
    assert policy.model_copy(update={field: type(policy)().record()[field]}) == type(policy)()
    assert stat_policy_record({name: value}) == {name.lower(): value} and stat_policy_record({}) is None
    env.setenv(name, "maybe")
    with pytest.raises(ValueError):
        config.stat_policy()


def test_agent_check_retable_defaults_off_and_reads_the_three_modes(monkeypatch):
    """T3-120 RETABLE: AGENT_CHECK_RETABLE off (default) | shadow | on; anything else is an error."""
    from backend.app.config import agent_check_retable

    monkeypatch.delenv("AGENT_CHECK_RETABLE", raising=False)
    assert agent_check_retable() == "off"
    for mode in ("shadow", "on", "off"):
        monkeypatch.setenv("AGENT_CHECK_RETABLE", mode)
        assert agent_check_retable() == mode
    monkeypatch.setenv("AGENT_CHECK_RETABLE", "maybe")
    with pytest.raises(ValueError):
        agent_check_retable()
