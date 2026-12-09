"""Citation checks for result documents (T3-14 docs/final_eval.md, T3-15 docs/demo.md), the phase 1 T1-15 rule:
every repo path a document names exists, and every number in a table whose last header is 출처 is in that source
(a decimal at its written places). Rows whose source says 검사 밖 (outside git) or — (still waiting) are not checked."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_PATH = re.compile(r"`((?:plans|evals|src|backend|frontend|docs|tests|scripts)/[\w./-]+\.\w+)`")
LINK = re.compile(r"\]\(([^)#]+)\)")
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
CODE = re.compile(r"`([^`]+)`")
UNCHECKED = "검사 밖"


def cited_paths(doc: str) -> set[str]:
    """Repo-relative paths named in backticks or as relative links from docs/."""
    paths = set(CODE_PATH.findall(doc))
    for target in LINK.findall(doc):
        if "://" not in target:
            paths.add(target[3:] if target.startswith("../") else (Path("docs") / target).as_posix())
    return paths


def sourced_rows(doc: str) -> list[tuple[list[str], str]]:
    """(value cells, source cell) for each row of a table whose last header is 출처."""
    rows, in_sourced = [], False
    for line in doc.splitlines():
        if not line.startswith("|"):
            in_sourced = False
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if cells[-1] == "출처":
            in_sourced = True
        elif in_sourced and not set(cells[0]) <= set("- :"):
            rows.append((cells[1:-1], cells[-1]))
    return rows


def _numbers(text: str) -> list[str]:
    return [n.replace(",", "") for n in NUMBER.findall(text)]


def has_number(source_numbers: list[float], written: str) -> bool:
    """A written number matches a source number rounded to the written places (0.82 ~ 0.8208, 23462 ~ 23462.33)."""
    places = len(written.split(".")[1]) if "." in written else 0
    want = float(written)
    return any(round(x, places) == want for x in source_numbers)


def unmatched_numbers(doc: str) -> list[str]:
    problems = []
    for values, source_cell in sourced_rows(doc):
        if UNCHECKED in source_cell or source_cell == "—":  # outside git, or a measurement still waiting
            continue
        link = LINK.search(source_cell)
        if not link:
            problems.append(f"row without a source or {UNCHECKED}: {values}")
            continue
        source = link.group(1)[3:]
        path = ROOT / source
        if not path.is_file():
            problems.append(f"no source file: {source!r}")
            continue
        text = path.read_text(encoding="utf-8")
        found = [float(n) for n in _numbers(text)]
        for cell in values:
            for code in CODE.findall(cell):
                if code not in text:
                    problems.append(f"`{code}` not in {source}")
            for n in _numbers(CODE.sub("", cell)):
                if not has_number(found, n):
                    problems.append(f"{n} not in {source}")
    return problems
