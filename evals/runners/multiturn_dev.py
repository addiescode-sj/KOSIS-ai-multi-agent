"""Agent graph for the multi-turn dev scenarios (T3-27): `run_eval --layer agent --agent evals.runners.multiturn_dev:build`.

run_eval calls the function with no arguments and --llm does not reach the agent layer, so the settings come from
the shell: STAT_PROVIDER (hcx default | openai | gemma | mock, as backend/app/config.py) for phase 1, and everything else the graph takes.

Search is a golden lookup instead of phase 2, so context handling is measured apart from retrieval quality:
- a question that contains a calculation_golden question verbatim gets that question's table (`found`);
- any other question ("부산은?", a rewrite that lost the wording) gets one fixed unrelated table (`found`), which is
  what a live search often does with a context-free fragment. A turn that misses its context then shows as
  lost_state / wrong args, not as a refusal (plans/T3-27.md, review 4).
Run the same scenarios through live search (backend.app.main:build_agent) once PostgreSQL (pgvector) is up.
"""

from __future__ import annotations

import inspect
import json
from pathlib import Path

from kosis_agent.graph.main_graph import build_graph
from kosis_agent.graph.state import new_checkpointer
from kosis_rag.schemas.io import SearchOutput, TableCandidate

from evals.schemas import DATASETS, TABLES

ROOT = Path(__file__).resolve().parents[2]
CALC = DATASETS / "calculation_golden.jsonl"
RETRIEVAL = DATASETS / "retrieval_golden.jsonl"
# A small table no golden question uses: what the lookup "finds" for a question it does not know
DISTRACTOR = "111_DT_1B040A30"  # 국제결혼 안내프로그램 이수현황 (9 KB), unrelated to every golden question


def candidate(key: str) -> TableCandidate:
    org_id, _, tbl_id = key.partition("_")
    return TableCandidate(key=key, org_id=org_id, tbl_id=tbl_id, table_name="", survey_name="", organization="",
                          period="", url="")


class GoldenLookupSearch:
    """Stands in for kosis_rag.api.SearchModule: .stream(SearchInput) -> ("output", SearchOutput)."""

    def __init__(self, calc_path: Path = CALC, distractor: str = DISTRACTOR, retrieval_path: Path = RETRIEVAL,
                 known: dict[str, str] | None = None):
        """known: question -> table key to use instead of the golden files (l3's oracle search, T3-32)."""
        if known is not None:
            self.known, self.distractor, self.questions = sorted(known.items(), key=lambda qk: -len(qk[0])), distractor, []
            return
        rows = [json.loads(line) for line in calc_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        known = {r["question"]: r["table_key"] for r in rows}
        if retrieval_path.is_file():  # retrieval golden questions get the first key of their gold slot
            for line in retrieval_path.read_text(encoding="utf-8").splitlines():
                r = json.loads(line) if line.strip() else {}
                if r.get("required"):
                    known.setdefault(r["question"], r["required"][0][0])
        # longest first, so a question that contains a shorter golden question still gets its own table
        self.known = sorted(known.items(), key=lambda qk: -len(qk[0]))
        self.distractor = distractor
        self.questions: list[str] = []

    def key_for(self, question: str) -> str:
        return next((key for q, key in self.known if q in question), self.distractor)

    def stream(self, inp):
        self.questions.append(inp.question)
        table = candidate(self.key_for(inp.question))
        yield "output", SearchOutput(question=inp.question, route="found", picked=[table], candidates=[table])


def table_regions_of(path: Path = TABLES):
    """Table key -> its 시도 names (phase 2 table_regions over data/tables.jsonl), for the T3-109 region check; None
    when the file is not there (the check then never judges, as with no table list)."""
    if not path.is_file():
        return None
    from kosis_rag.adapters.files import read_records
    from kosis_rag.shared.fields import table_regions

    records = {r.info.key: r for r in read_records(path)}
    return lambda key: table_regions(records[key]) if key in records else None


def build(known: dict[str, str] | None = None):
    """The graph under test with the golden lookup search, phase 1 from STAT_PROVIDER, and a checkpointer.

    known: question -> table key for the search (l3 passes its golden items: the oracle table, T3-32).

    INTERPRETER (rules | hybrid | llm) and INTERPRETER_MODEL (the LLM step's model, default gpt-4o-mini) are read
    the way the service reads them (backend/app/config.py, interpreter_llm)."""
    from backend.app.config import agent_config, stat_llm

    kwargs = {}
    params = inspect.signature(build_graph).parameters
    # T3-27 interpreter switch; the baseline graph (PR #9) has no such parameter
    if "interpreter" in params:
        from backend.app.config import interpreter_llm

        cfg = agent_config()
        kwargs.update(interpreter=cfg.interpreter, llm=interpreter_llm(cfg))
    if "splitter" in params:  # T3-28 multi-query splitter; the T3-27 graph has no such parameter
        from backend.app.config import splitter_llm

        kwargs.update(splitter=splitter_llm(agent_config()))
    if "stat_policy" in params:  # T1-34: the plan policy the service passes (STAT_CONFIDENCE ...); None = as before
        from backend.app.config import stat_policy

        kwargs.update(stat_policy=stat_policy())
    if "region_check" in params:  # T3-109: answer checks after phase 1 (AGENT_REGION_CHECK, AGENT_CALC_CHECK; default off)
        from backend.app.config import agent_calc_check, agent_region_check

        kwargs.update(region_check=agent_region_check(), calc_kinds=agent_calc_check())
        if kwargs["region_check"]:  # the golden search has no table list: the 시도 of a table come from tables.jsonl
            kwargs.update(regions_of=table_regions_of())
    if "check_retable" in params:  # T3-120: next candidate table after a cell_lacking refusal (AGENT_CHECK_RETABLE)
        from backend.app.config import agent_check_retable

        kwargs.update(check_retable=agent_check_retable())
    if "reading_ops" in params:  # T3-131: calculation words in the follow-up reading check (AGENT_READING_OPS)
        from backend.app.config import agent_reading_ops

        kwargs.update(reading_ops=agent_reading_ops())
    if "sub_workers" in params:  # T3-118: sub-questions of a decomposed turn at once (AGENT_SUB_WORKERS, 1 = one by one)
        from backend.app.config import agent_sub_workers

        kwargs.update(sub_workers=agent_sub_workers())
    if known is not None and "split" in params:  # l3: a part of a split golden question finds the distractor table
        kwargs.update(split=False)
    return build_graph(GoldenLookupSearch(known=known), stat_llm(), checkpointer=new_checkpointer(), **kwargs)
