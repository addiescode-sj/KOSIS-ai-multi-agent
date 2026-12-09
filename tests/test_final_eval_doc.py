"""docs/final_eval.md only cites what exists (T3-14): the checks are evals/doc_check.py."""

from pathlib import Path

import pytest

from evals.doc_check import ROOT, cited_paths, unmatched_numbers

DOC_PATH = ROOT / "docs" / "final_eval.md"

def test_cited_paths_exist():
    missing = sorted(p for p in cited_paths(DOC_PATH.read_text(encoding="utf-8")) if not (ROOT / p).exists())
    assert missing == []


def test_sourced_numbers_are_in_their_source():
    assert unmatched_numbers(DOC_PATH.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "old, new",
    [
        ("| 0.82 · 0.46 |", "| 0.83 · 0.46 |"),  # a rounded number off by one
        ("| 0.33 → 0.92 |", "| 0.33 → 0.91 |"),  # an after value copied wrong
        ("(../plans/T3-110.md)", "(../plans/T3-109.md)"),  # wrong plan as the source
        ("[evals/qa_live.py](../evals/qa_live.py)", "[evals/qa_live.py](../evals/qa_lives.py)"),  # no such file
    ],
)
def test_injected_errors_are_caught(old, new):
    doc = DOC_PATH.read_text(encoding="utf-8")
    assert old in doc
    broken = doc.replace(old, new, 1)
    assert [p for p in cited_paths(broken) if not (ROOT / p).exists()] or unmatched_numbers(broken)
