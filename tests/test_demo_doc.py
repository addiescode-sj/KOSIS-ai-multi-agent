"""docs/demo.md only cites what exists (T3-15): every path it names, every number in a sourced table is in its source,
and every demo question passed on the deployed service in the latest QA55 run (evals/qa55_live_history.jsonl)."""

import json
import re

import pytest

from evals.doc_check import ROOT, cited_paths, unmatched_numbers

DOC_PATH = ROOT / "docs" / "demo.md"
HISTORY = ROOT / "evals" / "qa55_live_history.jsonl"
TURN = re.compile(r"^\| ([A-HM]\d{1,2}(?:-\d)?) \|", re.M)


def test_cited_paths_exist():
    assert sorted(p for p in cited_paths(DOC_PATH.read_text(encoding="utf-8")) if not (ROOT / p).exists()) == []


def test_sourced_numbers_are_in_their_source():
    assert unmatched_numbers(DOC_PATH.read_text(encoding="utf-8")) == []


def test_every_demo_question_passed_on_the_deployed_service():
    last = json.loads(HISTORY.read_text(encoding="utf-8").splitlines()[-1])
    passed = {r["id"] for r in last["rows"] if r["passed"]}
    script = DOC_PATH.read_text(encoding="utf-8").split("## 3. 시연 각본")[1].split("**쓰지 않는 질문**")[0]
    turns = set(TURN.findall(script))
    assert turns and turns <= passed, sorted(turns - passed)


@pytest.mark.parametrize("old, new", [
    ("| 29,361 |", "| 29,631 |"),  # a demo value typed wrong
    ("| 787 → 774 |", "| 787 → 744 |"),  # a cleaning count off
])
def test_injected_errors_are_caught(old, new):
    doc = DOC_PATH.read_text(encoding="utf-8")
    assert old in doc
    assert unmatched_numbers(doc.replace(old, new, 1))
