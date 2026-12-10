"""The agent's settings from the shell environment: phase 2 search (IndexSpec, SearchOptions, stage 2 LLMConfig) and
phase 1 stat (its own LLMConfig), and the follow-up reader's LLM (interpreter_llm). The phase 1 and 2 modules read
no .env and no environment; this is where the app declares them.

Phase 3 reads its .env: the entry points (backend/app/main.py, evals, scripts) call kosis_agent.envfile.load_env_file()
first, which puts <repo>/.env into os.environ without overriding the shell (so `set X=...` still wins). This module
then reads os.environ. In the container compose passes the same file as `env_file`.

    KOSIS_WORKSPACE                                 repo root; data files default to <root>/data (phase 1 reads it too)
    DATABASE_URL VECTOR_COLLECTION                 PostgreSQL (+ pgvector: the vector store, T3-47) and the dense collection
    TEXT_FORMAT EMBED_CKPT RERANK_CKPT RERANK_MODE  table text check, query embedder, stage 1 cross-encoder
    EMBED_URL RERANK_URL                            query embedder / stage 1 on inference servers (inference/, deploy);
                                                    empty = loaded in this process from EMBED_CKPT / RERANK_CKPT
                                                    (backend/app/search_open.py)
    STAGE2 COND_FILTER ANSWER_K                     stage 2 LLM (clova | hcx | gpt | none), conditions, k default
    COND_SCOPE                                      which conditions filter: all (phase 2 default) | years (KOS-192 best L1:
                                                    only the years and the period range)
    STAGE2_MODEL STAGE2_BASE_URL STAGE2_API_KEY     stage 2 model (default phase 2's per STAGE2), an OpenAI-compatible server
                                                    (STAGE2=gpt only) and its key (default the STAGE2 key below) (T3-33)
    STAGE2_MAX_TOKENS                               stage 2 output cap (default phase 2's: 512 for gpt); a thinking model needs room
    STAGE2_PROMPT                                   stage 2 prompt: v4 (phase 2's own default) | v4m (v4 + a "together" multi-table
                                                    verdict, phase 2 T2-47 SearchOptions.stage2_prompt; T3-61) | v5m (short
                                                    table cards, T2-48) | v6m (default here since T3-81, DEFAULT_STAGE2_PROMPT:
                                                    question cards, the model lists tables per condition and code ranks; unless STAGE2_REASONING / STAGE2_MAX_TOKENS say
                                                    otherwise its requests ask for no thinking and 1024 tokens)
    HQ_BUILD HQ_WEIGHT HQ_BM25                      reverse HyDE question index (empty HQ_BUILD = off)
    BM25_WEIGHT                                     RRF weight of the BM25 list (default 1 = phase 2 default; 0 = dense order only, T3-23)
    HCX_API_KEY HCX_THINKING OPENAI_API_KEY         stage 2 keys (clova / hcx: HCX_API_KEY, gpt: OPENAI_API_KEY)
    STAT_PROVIDER STAT_MODEL STAT_RETRY_INTERVAL    phase 1 model (hcx = HCX-DASH-002 default | openai | gemma | light | mock), seconds before a retry
                                                    (T3-115 light = the answer sentence on the light Qwen AGENT_MODEL / AGENT_BASE_URL,
                                                    thinking off; needs STAT_PLAN_MODEL so planning stays on its model)
    STAT_CONFIDENCE STAT_FALLBACK STAT_PLAN_LAYOUT STAT_PLAN_MODEL    T1-34: phase 1 plan policy (stat_policy below; unset = as before)
    STAT_GROUP_SUM STAT_FILL_LOG                    T3-79: the same policy, sums of a group of ages and the fill step
                                                    (unset = as before)
    STAT_TODAY                                      T3-82: the date phase 1 counts this year / last year from (stat_today below;
                                                    unset = such a word is read as the latest period, as before)
    STAT_RANK_TOTALS                                T3-84: phase 1 rankings leave totals out (off | on, default off)
    STAT_COND_FILL                                  T3-86: the words phase 1's rules could not read are paired with names of the
                                                    table (off | values | full, default off)
    STAT_ASK_KIND                                   T3-87: an ordinal in a category's name asks for no ranking, and a rate asked and
                                                    not computed goes to the model's plan (off | label | full, default off)
    STAT_MULTI_MODE                                 T3-99 D3: plan (default) | per_table: phase 1 answers a several-table
                                                    question table by table and code computes the linking formula
    STAT_ASK_SHAPE                                  T3-99: phase 1 rules read "X의 비율" as X's share and "A와 B 중
                                                    어디가 더 ~" as a comparison (off | on, default off)
    STAT_REGION_SHORT                               T3-106: phase 1 reads a place by its name without 시/군/구 ("춘천" for
                                                    '춘천시') and picks among places of one name (off | on, default off)
    STAT_PERIOD_CAP                                 T3-107: the period a question leaves open is not after today (STAT_TODAY,
                                                    else the day asked): a projection table answers 2026, not 2072 (off | on)
    STAT_SINGLE_MODE                                T3-99 D3 one table: plan (default) | chain: phase 1 reads the values a
                                                    one-table question needs one by one and code computes the linking formula
    STAT_MULTI_NAMES                                T3-99 D1: phase 1 multi-table plan sees each table's names nearest to the
                                                    question, and a code a table lacks comes back with its nearest names (off | on)
    STAT_CONF_GATE                                  T3-100 G0: phase 1 doubts a rules' plan that leaves out a word only labels
                                                    hold, or reads a rate of one group of ages as a multiple (off | on, default off)
    STAT_PLAN_CHECK                                 T3-112: phase 1 checks every computed answer by one model call (question,
                                                    rewrite, plan, facts, the table's names) and, when it fails, plans it
                                                    once more by the model (off | shadow | on, default off; passed only
                                                    when not off: the phase 1 pin needs PlanPolicy.plan_check)
    STAT_ANSWER_PICK                                T3-117: before phase 1 writes the sentence, its sentence model picks the
                                                    facts the sentence must cite and the key number (off | shadow | on,
                                                    default off; on: the screen's key number comes from that pick and
                                                    AGENT_KEY_FACT is not called for it; passed only when not off)
    STAT_TABLE_REWRITE                              T3-104/T3-112: phase 1 rewrites a one-table question in the table's names
                                                    (off | on | slot | both: only what the rules left unresolved | always:
                                                    every question; passed only when not off)
    STAT_JSON_PLAN STAT_JSON_CHECKS                 T3-91: the model's own plan sees the names nearest to the question and code
                                                    checks it (off | shadow | fallback | first, default off; checks on | off)
    AGENT_REGION_CHECK                              T3-109 S1: after phase 1 answers, code compares the asked 시도 with the
                                                    places the answer read: another 시도 or only 전국 -> refuse (off | on)
    AGENT_CALC_CHECK                                T3-109 S2: a calculation phase 1's plan cannot do (count, N years in a row)
                                                    answered by the nearest lookup -> refuse and say what it can show
                                                    (off | on = count,streak | a comma list of count,streak,per_day,ratio,district_avg)
    STAT_RANK_N                                     T3-109 S2b: phase 1 reads "상위 N" and says and charts N places (off | on;
                                                    passed only when on: the phase 1 pin needs the T3-109 patch)
    STAT_UNIT_LABEL                                 T3-110 R5: phase 1 writes a unit after its number as its own label
                                                    ("4.5(천명당)", 1B81A23 "명 가임여자 1명당 명" -> the item's unit,
                                                    "47천명명" -> "47천명") (off | on; passed only when on: the phase 1
                                                    pin needs PlanPolicy.unit_label)
    STAT_CHECK_LOG                                  T3-120 R0: phase 1 keeps on its spans the model's own plan after a failed
                                                    check, the table rewrite and why a replan was or was not used (off | on)
    STAT_YEAR_WIDE                                  T3-120 R3: phase 1 reads a year said as 2100 (or 1000~1899, 2100~2999) as
                                                    asked, not only 19xx/20xx (off | on)
    STAT_PROJ_NOTE                                  T3-120 P2: phase 1 says a projection read at its latest period as "질문에
                                                    시점과 <가정>이 없어 ..." (both defaults named) (off | on)
    STAT_SUBTOTAL_FIX                               T3-120 R8: phase 1 reads 'A(단위): 계(범위)' beside other 'B(…): …' names
                                                    as A's subtotal, not the category's total (off | on; no index change)
    STAT_CHECK_CLAIMS                               T3-128: a failed check whose reason claims a place or an order among the
                                                    answer's ranked candidates that the computed values contradict passes
                                                    (check.final pass:claim_refuted) (off | on)
    STAT_RATIO_DIR                                  T3-129: 'A 대비 B 비율' keeps A as the reference through the table rewrite and
                                                    is answered as B / A x 100 % when both are counts (off | level)
    STAT_RATE_GATE                                  T3-130: a question asking a rate answered with no rate, share or ratio in
                                                    its main facts is refused (off | on)
    STAT_CHECK_FAIL                                 T3-120 R1: with STAT_PLAN_CHECK=on, a failed check the model's plan does not
                                                    mend is refused by its kind (cell the table lacks: no_item, period:
                                                    no_period, a calculation: out_of_scope with the CALC_REFUSAL words) in
                                                    place of the first answer with a caveat (off | shadow: recorded only | on)
    STAT_CHECK_ASKED                                T3-120 R2/R7: phase 1's checker writes what was asked (operations, shape,
                                                    whole, needs) and code compares it with the plan (off | shadow: recorded
                                                    only | on: an operation asked and not computed fails the check).
                                                    The five T3-120 switches are passed only when not off
    HCX_API_KEY                                     phase 1 key too (None: LLMKeyMissing when a phase 1 LLM step runs)
    ALT_TABLE_BUDGET                                candidate tables tried after a table-mismatch refusal (default 0 = off, T3-23)
    INTERPRETER INTERPRETER_MODEL                   follow-up reading and multi-query split (T3-28): rules | hybrid | llm (default llm, T3-95) and its
                                                    model (default stage2 = the 27B Qwen; gpt-* with OPENAI_API_KEY; HCX-* on ChatClovaX, *gemma* at Gemma_BASE_URL;
                                                    stage2 = the stage 2 server's model (STAGE2_BASE_URL / STAGE2_MODEL / STAGE2_API_KEY,
                                                    e.g. the self-hosted Qwen); no key = no LLM step: hybrid reads by rules)

The search names and defaults are phase 2's backend/app/config.py search_config_from_shell @56b4252 (which this repo
cannot import: its backend.app shadows phase 2's), so an unset variable means the phase 2 default. The phase 1 model
defaults are the T1-28 S5 HCX baseline run (HCX-DASH-002, temperature 0, max_tokens 1024, thinking none).
"""

from __future__ import annotations

import os
import warnings
from datetime import date
from pathlib import Path
from typing import NamedTuple

from pydantic import SecretStr

from kosis_chat.schemas.resources import LLMConfig as StatLLMConfig
from kosis_chat.schemas.resources import PlanPolicy
from kosis_rag.llm.config import LLMConfig as SearchLLMConfig
from kosis_rag.rerank import selectors
from kosis_rag.schemas.resources import OFF, IndexSpec, SearchOptions, VectorStoreConfig

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STAGE2_PROMPT = "v6m"  # T3-81: l1 102 questions v4m 66, v5m 68, v6m 72 correct (thinking off, 1024 tokens)
STAT_MODEL = "HCX-DASH-002"  # the phase 1 baseline model (T1-28 S5 HCX run: PASS 86 / 90)
STAGE2_KEY_ENV = {"clova": "HCX_API_KEY", "hcx": "HCX_API_KEY", "gpt": "OPENAI_API_KEY"}


class AgentConfig(NamedTuple):
    """Everything the agent graph is built from. Read it by name."""

    spec: IndexSpec
    options: SearchOptions
    stage2_llm: SearchLLMConfig | None  # None when stage 2 is off
    stat_llm: StatLLMConfig
    stat_retry_interval: float
    alt_table_budget: int  # T3-23: tables tried after the first one refuses for a table mismatch
    interpreter: str  # T3-27: rules | hybrid | llm (default llm since T3-95, src/kosis_agent/graph/context.py)
    interpreter_model: str  # T3-27: the LLM step's model (default stage2 since T3-95, interpreter_llm below)
    embed_url: str | None = None  # EMBED_URL: query embedder server (backend/app/search_open.py), None = local
    rerank_url: str | None = None  # RERANK_URL: stage 1 cross-encoder server, None = local (RERANK_CKPT)


def _env(name: str) -> str | None:
    return os.environ.get(name) or None


def workspace() -> Path:
    """KOSIS_WORKSPACE, else this repo's root (src/kosis_agent/__init__.py sets the same default for phase 1)."""
    return Path(_env("KOSIS_WORKSPACE") or REPO_ROOT)


def stage2_llm(name: str) -> SearchLLMConfig | None:
    """The stage 2 LLM: phase 2's default config for the name with its key and HCX_THINKING; None when off.

    Stage 2's own variables (phase 2 PR #48, T3-33): STAGE2_MODEL swaps the model, STAGE2_BASE_URL points at an
    OpenAI-compatible server (phase 2 uses it only on its openai provider, i.e. STAGE2=gpt) and STAGE2_API_KEY is
    that server's key; without it the STAGE2 name's usual key (STAGE2_KEY_ENV). evals.config calls this too.
    STAGE2_MAX_TOKENS caps the output (thinking tokens count toward it; Qwen 3.8 reasoning levels); unset = phase 2's."""
    if name in OFF or name not in selectors.LLM_RERANKERS:
        return None
    config = selectors.default_config(name, api_key=_env("STAGE2_API_KEY") or _env(STAGE2_KEY_ENV[name]),
                                      thinking=(_env("HCX_THINKING") or "none").strip().lower(),
                                      model=_env("STAGE2_MODEL"), base_url=_env("STAGE2_BASE_URL"))
    max_tokens = (_env("STAGE2_MAX_TOKENS") or "").strip()
    update: dict = {"max_tokens": int(max_tokens)} if max_tokens else {}
    # T3-74 STAGE2_REASONING off | low | medium | xhigh: the reasoning level of the stage 2 request only (self-hosted
    # Qwen 3.8; the other callers of that server are not changed). Unset = nothing is sent, as before. A thinking level
    # needs room: thinking tokens count toward the output cap, so without STAGE2_MAX_TOKENS the cap becomes 8192.
    reasoning = (_env("STAGE2_REASONING") or "").strip().lower()
    if reasoning:
        if reasoning not in ("off", "low", "medium", "xhigh"):
            raise ValueError(f"STAGE2_REASONING must be off, low, medium or xhigh, not {reasoning!r}")
        if config.provider != "openai" or not config.base_url:
            raise ValueError("STAGE2_REASONING needs STAGE2=gpt with STAGE2_BASE_URL (a self-hosted model)")
        update["reasoning"] = reasoning
        if reasoning != "off" and not max_tokens:
            update["max_tokens"] = 8192
    return config.model_copy(update=update) if update else config


# STAT_PROVIDER=openai | gemma (T3-28): phase 1 on an OpenAI-compatible chat model through the provider this repo
# registers (kosis_agent.services.openai_stat); default model, key variable and base URL variable per name
OPENAI_STAT = {"openai": ("gpt-4o-mini", "OPENAI_API_KEY", None),
               "gemma": ("google/gemma-4-31B-it-qat-w4a16-ct", "Gemma_API_KEY", "Gemma_BASE_URL")}


def stat_llm() -> StatLLMConfig:
    """The phase 1 model, HCX-DASH-002 by default (STAT_PROVIDER hcx, HCX_API_KEY). Keys are SecretStr (never in repr,
    logs or dumps); mock needs none and keeps that model name, as the phase 1 mock baseline (s0-mock-c) recorded it.
    openai / gemma run phase 1 on gpt-4o-mini / the self-hosted Gemma (OPENAI_STAT), for model comparisons (T3-28).
    light (T3-115): the light Qwen of AGENT_MODEL / AGENT_BASE_URL / AGENT_API_KEY (no key = STAGE2_API_KEY, the same
    vLLM key), thinking off. This model writes the answer sentence (and the legacy chatbot, STAT_FALLBACK=chatbot); the
    planning steps keep STAT_PLAN_MODEL, which light requires (without it planning would move to the light model too)."""
    provider = (_env("STAT_PROVIDER") or "hcx").strip().lower()
    if provider == "light":
        from kosis_agent.services.openai_stat import LIGHT_PROVIDER, register

        model, base_url = _env("AGENT_MODEL"), _env("AGENT_BASE_URL")
        if not model or not base_url:
            raise ValueError("STAT_PROVIDER=light needs AGENT_MODEL and AGENT_BASE_URL (the light Qwen server)")
        if not (_env("STAT_PLAN_MODEL") or "").strip():
            raise ValueError("STAT_PROVIDER=light needs STAT_PLAN_MODEL (e.g. stage2): planning must not move to the light model")
        register()
        key = _env("AGENT_API_KEY") or _env("STAGE2_API_KEY") or "EMPTY"
        # STAT_MODEL is not read here: a server that names HCX-DASH-002 there would send that name to the Qwen server
        return StatLLMConfig(api_key=SecretStr(key), model=model, provider=LIGHT_PROVIDER,
                             base_url=base_url)
    if provider in OPENAI_STAT:
        from kosis_agent.services.openai_stat import PROVIDER, register

        register()
        model, key_var, url_var = OPENAI_STAT[provider]
        key = _env(key_var)
        extra = {"base_url": _env(url_var)} if url_var and _env(url_var) else {}
        return StatLLMConfig(api_key=SecretStr(key) if key else None, model=_env("STAT_MODEL") or model,
                             provider=PROVIDER, **extra)
    key = _env("HCX_API_KEY")
    return StatLLMConfig(api_key=SecretStr(key) if key and provider != "mock" else None,
                         model=_env("STAT_MODEL") or STAT_MODEL, provider=provider)


def _choice(name: str, default: str, allowed: tuple[str, ...]) -> str:
    value = (_env(name) or default).strip().lower()
    if value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}, not {value!r}")
    return value


def stat_plan_llm() -> StatLLMConfig | None:
    """T1-34: the model of phase 1's planning steps (fill, plan, multi-table plan) on an OpenAI-compatible server; the
    sentence stays on the STAT_PROVIDER model. STAT_PLAN_MODEL (unset = None: the planning steps use the STAT_PROVIDER
    model too); "stage2" = the stage 2 re-ranker's model and server (STAGE2_MODEL / STAGE2_BASE_URL / STAGE2_API_KEY,
    the 27B Qwen). Else STAT_PLAN_BASE_URL and STAT_PLAN_API_KEY go with it (no base URL = the OpenAI address).
    STAT_PLAN_MAX_TOKENS (default 4096; a thinking model needs more) and STAT_PLAN_TIMEOUT (seconds, default 120)."""
    model = (_env("STAT_PLAN_MODEL") or "").strip()
    if not model:
        return None
    from kosis_agent.services.openai_stat import PROVIDER, register

    register()
    if model.lower() == "stage2":
        model, base_url, key = _env("STAGE2_MODEL"), _env("STAGE2_BASE_URL"), _env("STAGE2_API_KEY")
        if not model or not base_url:
            raise ValueError("STAT_PLAN_MODEL=stage2 needs STAGE2_MODEL and STAGE2_BASE_URL")
    else:
        base_url, key = _env("STAT_PLAN_BASE_URL"), _env("STAT_PLAN_API_KEY") or _env("OPENAI_API_KEY")
    extra = {"base_url": base_url} if base_url else {}
    return StatLLMConfig(api_key=SecretStr(key or "EMPTY"), model=model, provider=PROVIDER,
                         max_tokens=int(_env("STAT_PLAN_MAX_TOKENS") or 4096),
                         timeout_seconds=float(_env("STAT_PLAN_TIMEOUT") or 120), **extra)


def stat_today() -> date | None:
    """T3-82: STAT_TODAY, the date phase 1 counts a year said from today from: empty (default) = None, YYYY-MM-DD =
    that date (evaluations: a run can be repeated), "today" = the date when this is read (a service reads it once,
    when it builds its graph)."""
    value = (_env("STAT_TODAY") or "").strip().lower()
    if not value:
        return None
    if value == "today":
        return date.today()
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"STAT_TODAY must be YYYY-MM-DD, today or empty, not {value!r}") from None


def _unless_off(field: str, value: str) -> dict:
    """T3-112: {field: value} when the switch is set, {} at its default "off" (an older phase 1 pin has no such field)."""
    return {} if value == "off" else {field: value}


def stat_policy() -> PlanPolicy | None:
    """T1-34: how phase 1 chooses a question's plan (kosis_chat PlanPolicy), from STAT_CONFIDENCE (off | note | model),
    STAT_FALLBACK (chatbot | refuse), STAT_PLAN_LAYOUT (v1 | v2) and STAT_PLAN_MODEL (stat_plan_llm); T3-79:
    STAT_GROUP_SUM and STAT_FILL_LOG (off | on).
    STAT_FILL_LOG=on puts the fill's message and reply on the spans (Jaeger too): evaluations only. STAT_TODAY (T3-82,
    stat_today): the date a year said from today is counted from. STAT_RANK_TOTALS (T3-84, off | on): rankings are
    computed without totals and never answer one. STAT_COND_FILL (T3-86, off | values | full): the words the rules could
    not read are paired with names of the table. STAT_ASK_KIND (T3-87, off | label | full): label, an ordinal that is a part
    of a category's name asks for no ranking, and a ratio word beside two cells in % for no multiple; full, also a rate asked and not computed goes to the model's plan (only with
    STAT_CONFIDENCE=model or model_wide: with off and note full is label). STAT_JSON_PLAN (T3-91, off | shadow | fallback |
    first): the model's own plan with the names nearest to the question and code checks against it; STAT_JSON_CHECKS=off
    measures the names alone. None when every
    one is unset or at its default: phase 1 is then called exactly as before."""
    switch = ("off", "on")
    policy = PlanPolicy(confidence=_choice("STAT_CONFIDENCE", "off", ("off", "note", "model", "model_wide")),
                        fallback=_choice("STAT_FALLBACK", "chatbot", ("chatbot", "refuse")),
                        plan_layout=_choice("STAT_PLAN_LAYOUT", "v1", ("v1", "v2", "v3", "v4")), plan_llm=stat_plan_llm(),
                        group_sum=_choice("STAT_GROUP_SUM", "off", ("off", "on", "chain")),
                        fill_log=_choice("STAT_FILL_LOG", "off", switch), today=stat_today(),
                        rank_totals=_choice("STAT_RANK_TOTALS", "off", switch),
                        cond_fill=_choice("STAT_COND_FILL", "off", ("off", "values", "full")),
                        ask_kind=_choice("STAT_ASK_KIND", "off", ("off", "label", "full")),
                        json_plan=_choice("STAT_JSON_PLAN", "off", ("off", "shadow", "fallback", "first")),
                        json_checks=_choice("STAT_JSON_CHECKS", "on", ("on", "off")),
                        conf_gate=_choice("STAT_CONF_GATE", "off", switch),
                        multi_names=_choice("STAT_MULTI_NAMES", "off", switch),
                        multi_mode=_choice("STAT_MULTI_MODE", "plan", ("plan", "per_table")),
                        single_mode=_choice("STAT_SINGLE_MODE", "plan", ("plan", "chain")),
                        ask_shape=_choice("STAT_ASK_SHAPE", "off", switch),
                        region_short=_choice("STAT_REGION_SHORT", "off", switch),
                        period_cap=_choice("STAT_PERIOD_CAP", "off", switch),
                        # T3-109 S2b: only when on, so a phase 1 pin without PlanPolicy.rank_n still loads when off
                        **({"rank_n": "on"} if _choice("STAT_RANK_N", "off", switch) == "on" else {}),
                        # T3-110 R5: only when on, so a phase 1 pin without PlanPolicy.unit_label still loads when off
                        **({"unit_label": "on"} if _choice("STAT_UNIT_LABEL", "off", switch) == "on" else {}),
                        # T3-112: only when not off, so a phase 1 pin without them still loads when off
                        **_unless_off("plan_check", _choice("STAT_PLAN_CHECK", "off", ("off", "shadow", "on"))),
                        **_unless_off("table_rewrite", _choice("STAT_TABLE_REWRITE", "off",
                                                               ("off", "on", "slot", "both", "always"))),
                        # T3-117: only when not off (an older phase 1 pin has no PlanPolicy.answer_pick)
                        **_unless_off("answer_pick", _choice("STAT_ANSWER_PICK", "off", ("off", "shadow", "on"))),
                        # T3-120: only when not off (an older phase 1 pin has none of them)
                        **_unless_off("check_log", _choice("STAT_CHECK_LOG", "off", switch)),
                        **_unless_off("year_wide", _choice("STAT_YEAR_WIDE", "off", switch)),
                        **_unless_off("proj_note", _choice("STAT_PROJ_NOTE", "off", switch)),
                        **_unless_off("check_fail", _choice("STAT_CHECK_FAIL", "off", ("off", "shadow", "on"))),
                        **_unless_off("check_asked", _choice("STAT_CHECK_ASKED", "off", ("off", "shadow", "on"))),
                        **_unless_off("subtotal_fix", _choice("STAT_SUBTOTAL_FIX", "off", switch)),
                        # T3-128 / T3-129 / T3-130: only when not off (an older phase 1 pin has none of them)
                        **_unless_off("check_claims", _choice("STAT_CHECK_CLAIMS", "off", switch)),
                        **_unless_off("ratio_dir", _choice("STAT_RATIO_DIR", "off", ("off", "level"))),
                        **_unless_off("rate_gate", _choice("STAT_RATE_GATE", "off", switch)))
    return None if policy == PlanPolicy() else policy


def interpreter_chat_model(cfg):
    """The chat model behind the LLM steps (T3-27 follow-up reader, T3-28 multi-query splitter): INTERPRETER_MODEL
    (default stage2, T3-95) on ChatOpenAI with OPENAI_API_KEY for gpt-*, on ChatOpenAI at Gemma_BASE_URL with
    Gemma_API_KEY for *gemma*, else ChatClovaX with HCX_API_KEY; None (rules only) when the interpreter is "rules".
    A missing key is not an error here: the hybrid steps then read by rules, as with no model set."""
    model = cfg.interpreter_model or ""
    if model.strip().lower() == "stage2":  # the stage 2 / multi-agent judge server (self-hosted Qwen, OpenAI-compatible)
        return _stage2_chat_model() if cfg.interpreter != "rules" else None
    gpt = model.lower().startswith("gpt")
    gemma = "gemma" in model.lower()  # self-hosted OpenAI-compatible server: Gemma_BASE_URL + Gemma_API_KEY
    key = _env("OPENAI_API_KEY" if gpt else "Gemma_API_KEY" if gemma else "HCX_API_KEY")
    if not model or not key or cfg.interpreter == "rules":
        return None
    if gpt or gemma:
        from langchain_openai import ChatOpenAI

        base_url = _env("Gemma_BASE_URL") if gemma else None
        return ChatOpenAI(model=model, api_key=key, base_url=base_url, temperature=0, timeout=30, max_retries=2)
    from langchain_naver import ChatClovaX

    return ChatClovaX(model=model, api_key=key, temperature=0, timeout=30, max_retries=2)


def _stage2_chat_model():
    """INTERPRETER_MODEL=stage2: ChatOpenAI on STAGE2_BASE_URL with STAGE2_MODEL (key STAGE2_API_KEY, else
    OPENAI_API_KEY, else "EMPTY" for a keyless vLLM), as agent_judge does; None without model or
    URL (hybrid then reads by rules). Thinking off: the reader and the splitter answer one JSON line."""
    model, base_url = _env("STAGE2_MODEL"), _env("STAGE2_BASE_URL")
    if not model or not base_url:
        return None
    from langchain_openai import ChatOpenAI

    key = _env("STAGE2_API_KEY") or _env("OPENAI_API_KEY") or "EMPTY"
    return ChatOpenAI(model=model, base_url=base_url, api_key=key, temperature=0, timeout=30, max_retries=2,
                      extra_body={"chat_template_kwargs": {"enable_thinking": False}})


def interpreter_llm(cfg):
    """The follow-up reader's LLM step (T3-27) on interpreter_chat_model, None for rules only."""
    from kosis_agent.graph.context import make_llm_reader

    model = interpreter_chat_model(cfg)
    return make_llm_reader(model) if model is not None else None


def splitter_llm(cfg):
    """The multi-query splitter's LLM step (T3-28) on the same model, None for rules only. It runs only on turns the
    rules defer (two measures joined by a connective ending)."""
    from kosis_agent.graph.multiquery import make_llm_splitter

    model = interpreter_chat_model(cfg)
    return make_llm_splitter(model) if model is not None else None


def agent_steps() -> str:
    """T3-03 ReAct step judgments: AGENT_STEPS off | a | b (default b, src/kosis_agent/graph/react.py)."""
    steps = (_env("AGENT_STEPS") or "b").strip().lower()
    if steps not in ("off", "a", "b"):
        raise ValueError(f"AGENT_STEPS must be off, a or b, not {steps!r}")
    return steps


def agent_understand() -> str:
    """T3-108: AGENT_UNDERSTAND split | joint (default split = the current two judgments, understand then the follow-up
    reader). joint: one 27B call reads the topic's earlier questions and decides the action and the follow-up reading
    together. It needs the step judge and INTERPRETER=llm; otherwise the graph runs split (a warning here)."""
    mode = (_env("AGENT_UNDERSTAND") or "split").strip().lower()
    if mode not in ("split", "joint"):
        raise ValueError(f"AGENT_UNDERSTAND must be split or joint, not {mode!r}")
    if mode == "joint" and (agent_steps() == "off" or (_env("INTERPRETER") or "llm").strip().lower() != "llm"):
        warnings.warn("AGENT_UNDERSTAND=joint needs AGENT_STEPS a|b and INTERPRETER=llm; running split", stacklevel=2)
    return mode


def agent_region_check() -> bool:
    """T3-109 S1: AGENT_REGION_CHECK on | off (default off). on = the summarize_stat tool compares the asked 시도 with
    the places the answer read (src/kosis_agent/graph/answer_checks.py) and refuses on a mismatch."""
    return _choice("AGENT_REGION_CHECK", "off", ("off", "on")) == "on"


def agent_check_retable() -> str:
    """T3-120 RETABLE: AGENT_CHECK_RETABLE off (default) | shadow | on. When phase 1 refuses the first table because the
    asked cell is not in it (check.final refused:cell_lacking, needs STAT_CHECK_FAIL=on), on asks the next search
    candidate once; shadow only records would_retable in the trace."""
    return _choice("AGENT_CHECK_RETABLE", "off", ("off", "shadow", "on"))


def agent_reading_ops() -> bool:
    """T3-131: AGENT_READING_OPS on | off (default off). on = when the user's follow-up names a calculation (%, 퍼센트,
    비율, 합치면, 대비, 차지 ...), the 27B standalone sentence may use calculation words (퍼센트, 비율, 비중, 합계, 합,
    대비, 차지) that neither question has, instead of failing verify_reading (src/kosis_agent/graph/context.py)."""
    return _choice("AGENT_READING_OPS", "off", ("off", "on")) == "on"


def agent_calc_check() -> tuple[str, ...]:
    """T3-109 S2: AGENT_CALC_CHECK off (default) | on (= count,streak) | a comma list of kinds (answer_checks.CALC_KINDS).
    The kinds whose question gets a refusal with what can be shown instead when phase 1 answered without that calculation."""
    from kosis_agent.graph.answer_checks import parse_calc_check

    return parse_calc_check(_env("AGENT_CALC_CHECK") or "off")


def agent_prefetch() -> bool:
    """T3-60: AGENT_PREFETCH (default on) starts the search candidates (parse .. rerank1, no LLM) on the user's words
    while understand waits for the Qwen judgment; 0 / false / off turns it off."""
    value = (_env("AGENT_PREFETCH") or "1").strip().lower()
    if value not in ("1", "true", "on", "0", "false", "off"):
        raise ValueError(f"AGENT_PREFETCH must be 1 or 0, not {value!r}")
    return value in ("1", "true", "on")


def agent_sub_workers() -> int:
    """T3-118: AGENT_SUB_WORKERS (default 4) = how many sub-questions of a decomposed turn run at once (search, then
    phase 1). 1 runs them one after another (the behaviour before T3-118)."""
    value = (_env("AGENT_SUB_WORKERS") or "4").strip()
    if not value.isdigit() or int(value) < 1:
        raise ValueError(f"AGENT_SUB_WORKERS must be a whole number of at least 1, not {value!r}")
    return int(value)


def agent_rewrite() -> str:
    """T3-72: AGENT_REWRITE off | search | calc | both (default off): whether the table search uses the rewritten
    sentence of src/kosis_agent/graph/queries.py. T3-113: there is no calculation sentence any more (phase 1 rewrites the
    question in the chosen table's names, STAT_TABLE_REWRITE): both is search, and calc is off (a warning). With it on,
    set STAT_TODAY=today too, so that phase 1 reads "작년" from today as the search does."""
    mode = (_env("AGENT_REWRITE") or "off").strip().lower()
    if mode not in ("off", "search", "calc", "both"):
        raise ValueError(f"AGENT_REWRITE must be off, search, calc or both, not {mode!r}")
    if mode == "calc":
        warnings.warn("AGENT_REWRITE=calc: there is no calculation sentence since T3-113; running off", stacklevel=2)
        return "off"
    return mode


def agent_multi_search() -> bool:
    """T3-73: AGENT_MULTI_SEARCH on | off (default off). on = a question with two or more indicators searches candidates
    once per indicator and merges them (graph/main_graph.py candidates_node). Needs the rewrite model (REWRITE_* or
    STAGE2_*): without it the switch has no effect."""
    mode = (_env("AGENT_MULTI_SEARCH") or "off").strip().lower()
    if mode not in ("off", "on"):
        raise ValueError(f"AGENT_MULTI_SEARCH must be off or on, not {mode!r}")
    return mode == "on"


def agent_composite() -> bool:
    """T3-100: AGENT_COMPOSITE on | off (default off). on = a question that needs two or three tables (rule split, or
    one search sentence per indicator) asks phase 1's multi-table path once with the original question, and review
    checks the answer covers the asked years and tables. Uses the per-indicator search sentences, so it needs the
    rewrite model (REWRITE_* or STAGE2_*) like AGENT_MULTI_SEARCH."""
    mode = (_env("AGENT_COMPOSITE") or "off").strip().lower()
    if mode not in ("off", "on"):
        raise ValueError(f"AGENT_COMPOSITE must be off or on, not {mode!r}")
    return mode == "on"


def agent_rewriter():
    """T3-72: the model that writes the search sentences, on an OpenAI-compatible server:
    REWRITE_MODEL / REWRITE_BASE_URL / REWRITE_API_KEY, each defaulting to the stage 2 re-ranker's STAGE2_* (the 27B
    Qwen; AGENT_MODEL, the light step judge, is not the default). None with AGENT_REWRITE=off or without a model and
    base URL: every stage then keeps the original sentence."""
    model = _env("REWRITE_MODEL") or _env("STAGE2_MODEL")
    base_url = _env("REWRITE_BASE_URL") or _env("STAGE2_BASE_URL")
    if not model or not base_url or (agent_rewrite() == "off" and not agent_multi_search() and not agent_composite()):
        return None
    from langchain_openai import ChatOpenAI

    from kosis_agent.graph.react import Judge

    key = _env("REWRITE_API_KEY") or _env("STAGE2_API_KEY") or "EMPTY"
    return Judge(ChatOpenAI(model=model, api_key=key, base_url=base_url, temperature=0, timeout=30, max_retries=1))


def agent_key_fact():
    """12/3 QA: the judge that picks, among the numbers an answer cites, the one the question asks for (the card's 핵심
    수치): AGENT_KEY_FACT off | on (default off) on the light judge AGENT_MODEL / AGENT_BASE_URL / AGENT_API_KEY (the 8B,
    served as qwen3-8b on the GPU server's port 8004; thinking off; no AGENT_API_KEY = STAGE2_API_KEY, the same vLLM key).
    AGENT_* is the light judge's one set of names for every step that moves to it (images before T3-95 read it for every
    step judgment: drop it from the env before rolling back to one). None when off, or on without a model and base URL:
    the screen then shows the first cited number."""
    if _choice("AGENT_KEY_FACT", "off", ("off", "on")) == "off":
        return None
    model, base_url = _env("AGENT_MODEL"), _env("AGENT_BASE_URL")
    if not model or not base_url:
        return None
    from langchain_openai import ChatOpenAI

    from kosis_agent.graph.react import Judge

    key = _env("AGENT_API_KEY") or _env("STAGE2_API_KEY") or "EMPTY"  # the 8B and the 27B share one vLLM key
    return Judge(ChatOpenAI(model=model, base_url=base_url, api_key=key, temperature=0, timeout=15, max_retries=1,
                            extra_body={"chat_template_kwargs": {"enable_thinking": False}}))


def agent_judge():
    """T3-03 step judge on the stage 2 server's model (T3-95: the 27B Qwen, STAGE2_MODEL / STAGE2_BASE_URL /
    STAGE2_API_KEY, thinking off). AGENT_MODEL / AGENT_BASE_URL (the light 8B judge) are no longer read.
    None (no judge: every turn searches) without a model and base URL, or with AGENT_STEPS=off."""
    if agent_steps() == "off":
        return None
    model = _stage2_chat_model()
    if model is None:
        return None
    from kosis_agent.graph.react import Judge

    return Judge(model)


def vector_store() -> VectorStoreConfig:
    """The vector store (T3-47): DATABASE_URL - the same PostgreSQL as the conversation store; its SQLAlchemy form
    postgresql+psycopg:// is accepted - and VECTOR_COLLECTION, the dense collection (was CHROMA_COLLECTION).
    Default: the compose postgres on localhost."""
    url = _env("DATABASE_URL")
    return VectorStoreConfig(**({"url": url} if url else {}), collection=_env("VECTOR_COLLECTION"))


def agent_config() -> AgentConfig:
    """The agent's settings from os.environ (.env already loaded into it by the entry point, shell values first).

    Data files default to <workspace>/data (tables.jsonl, sigungu.json, hq/); the phase 2 defaults would be
    vendor/phase2/data. EMBED_CKPT / RERANK_CKPT are passed as given (as phase 2 does, so the L1 config fingerprint
    matches phase 2's dumps): a relative path is read from the current folder, so start from the repo root
    (the container's is /app) or give absolute paths.
    """
    root = workspace()
    data = root / "data"
    # COND_SCOPE (KOS-192 best L1: years) is passed only when set, so phase 2's default stays the default
    scope = (_env("COND_SCOPE") or "").strip().lower()
    # STAGE2_PROMPT: unset = v6m (T3-81), not phase 2's own default (v4)
    prompt = (_env("STAGE2_PROMPT") or "").strip().lower() or DEFAULT_STAGE2_PROMPT
    options = SearchOptions(
        **({"cond_scope": scope} if scope else {}),
        stage2_prompt=prompt,
        cond_filter=(_env("COND_FILTER") or "on").strip().lower() not in OFF,
        rerank_mode=_env("RERANK_MODE") or "blend",
        stage2=(_env("STAGE2") or "none").strip().lower(),
        answer_k=int(_env("ANSWER_K") or 5),
        hq_weight=float(_env("HQ_WEIGHT") or 1.0),
        # T3-23: RRF weight of the BM25 list. Unset = 1.0, the phase 2 default (the E2s-e2 service and the 11/23 e2e
        # baseline ran with it); BM25_WEIGHT=0 = dense order only (A1-e3 best on kos192 / dev13)
        bm25_weight=float(_env("BM25_WEIGHT") or 1.0),
        hq_bm25=(_env("HQ_BM25") or "off").strip().lower() not in OFF,
    )
    spec = IndexSpec(
        tables=data / "tables.jsonl",
        sigungu=data / "sigungu.json",
        hq_root=data / "hq",
        vector_store=vector_store(),
        text_format=_env("TEXT_FORMAT"),
        embed_ckpt=_env("EMBED_CKPT"),
        rerank_ckpt=_env("RERANK_CKPT"),
        hq_build=(_env("HQ_BUILD") or "").strip() or None,
    )
    return AgentConfig(spec=spec, options=options, stage2_llm=stage2_llm(options.stage2), stat_llm=stat_llm(),
                       stat_retry_interval=float(_env("STAT_RETRY_INTERVAL") or 0.0),
                       alt_table_budget=int(_env("ALT_TABLE_BUDGET") or 0),
                       interpreter=(_env("INTERPRETER") or "llm").strip().lower(),  # T3-95: the 27B reads every follow-up
                       # T3-95: the stage 2 server's 27B Qwen (was gpt-4o-mini, T3-27)
                       interpreter_model=_env("INTERPRETER_MODEL") or "stage2",
                       embed_url=(_env("EMBED_URL") or "").strip() or None,
                       rerank_url=(_env("RERANK_URL") or "").strip() or None)
