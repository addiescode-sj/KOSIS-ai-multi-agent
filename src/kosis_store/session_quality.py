"""Multi-turn session quality signals over logged turns (T3-111, Linear KOS-176, plans/T3-111.md). Offline only.

Users rarely press feedback buttons, so bad sessions are found from what they did next:

- repeat: the same question again (same conversation, a new conversation within 10 minutes, or a retry button)
- rephrase: the earlier turn re-asked with other words or added conditions (refinement re-ask)
- negative: the next turn corrects or complains ("아니", "그게 아니라", "틀렸어")
- abandon_after_refusal: the conversation ends on a refusal, failure, error or abort

The labels follow the fixed labeling table in the plan. A conversation is `bad` on any repeat, negative reaction or
abandon, `suspect` on a rephrase only, `ok` otherwise. The same pairs go to the offline LLM judge
(scripts/session_quality_llm.py); both results are stored side by side in `turn_quality` (source rule | llm).

    python -m kosis_store.session_quality detect --input qlog.tsv --out rule.jsonl [--now 2026-12-07T02:30:00]
    python -m kosis_store.session_quality load --file rule.jsonl --source rule --run-id <id>   # DATABASE_URL

Side effects: none, except `load` and the `load` command, which write `turn_quality` rows.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy.orm import Session

BAD_OUTCOMES = ("refused", "failed", "error", "aborted")
WINDOW = timedelta(minutes=10)  # a re-ask or repeat comes within this gap
OPEN_WINDOW = timedelta(minutes=30)  # a conversation that ended this recently may still go on: no abandon verdict
REPEAT_SIM = 0.8  # character-bigram Jaccard: (almost) the same sentence
REPHRASE_SIM = 0.6  # after an answer: largely the same words with no condition swapped
RETRY_SIM = 0.3  # after a refusal, clarify or failure: the same intent tried again
CANDIDATE_SIM = 0.3  # a first turn and an earlier turn of another conversation become a pair from here

NEGATIVE = re.compile(
    r"^\s*(아니(?!면)|아뇨|아닌데)|그게 아니|그거 말고|그건 말고|틀렸|틀린\s?(거|것|답|숫자|값)|잘못\s?(나|알려|됐|된)|엉뚱"
    r"|다시\s?(알려|해|찾아|말해|계산)|이상한데|왜\s.{0,12}(안\s?나와|안\s?돼|못\s?해|만\s?나와)")
REGIONS = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "충청", "전북",
           "전남", "전라", "경북", "경남", "경상", "제주", "전국")
YEAR = re.compile(r"(?:19|20)\d{2}")


@dataclass(frozen=True)
class Turn:
    request_id: str
    conversation_id: str
    turn_index: int
    created_at: datetime
    question: str | None  # masked; None after the retention period
    outcome: str
    retry_of: str | None = None


@dataclass(frozen=True)
class Pair:
    prev: Turn
    turn: Turn
    same_conversation: bool

    @property
    def key(self) -> tuple[str, str]:
        return self.prev.request_id, self.turn.request_id


@dataclass(frozen=True)
class Signals:
    repeat: bool = False
    rephrase: bool = False
    negative: bool = False


@dataclass(frozen=True)
class TurnRow:
    """One turn_quality row before it is stored (codes and ids only)."""

    request_id: str
    repeat_of: str | None
    rephrase_of: str | None
    negative_reaction: bool | None
    abandon_after_refusal: bool | None
    session_label: str


def _norm(text: str) -> str:
    return re.sub(r"[\s?!.,~\"']", "", text).lower()


def similarity(a: str, b: str) -> float:
    """Character-bigram Jaccard of the two sentences without spaces and punctuation (0..1)."""
    sa, sb = _norm(a), _norm(b)
    ga = {sa[i:i + 2] for i in range(len(sa) - 1)}
    gb = {sb[i:i + 2] for i in range(len(sb) - 1)}
    return len(ga & gb) / len(ga | gb) if ga and gb else 0.0


def conditions(text: str) -> set[str]:
    """The years and regions a question names: a follow-up that swaps one of them is a new ask, not a re-ask."""
    return set(YEAR.findall(text)) | {r for r in REGIONS if r in text}


def conversations(turns: list[Turn]) -> dict[str, list[Turn]]:
    out: dict[str, list[Turn]] = {}
    for t in sorted(turns, key=lambda t: (t.turn_index, t.created_at)):
        out.setdefault(t.conversation_id, []).append(t)
    return out


def pairs(turns: list[Turn]) -> list[Pair]:
    """The turn pairs both detectors judge: every two consecutive turns of a conversation, and for each conversation's
    first turn the most similar earlier turn of another conversation within WINDOW (CANDIDATE_SIM or more): people
    open a new chat and ask again, and the browser session id is not in the operator list."""
    convs = conversations(turns)
    out = [Pair(c[i - 1], c[i], True) for c in convs.values() for i in range(1, len(c))]
    timeline = sorted(turns, key=lambda t: t.created_at)
    firsts = {c[0].request_id for c in convs.values()}
    for i, t in enumerate(timeline):
        if t.request_id not in firsts or t.question is None:
            continue
        best: tuple[float, Turn] | None = None
        for p in reversed(timeline[:i]):
            if t.created_at - p.created_at > WINDOW:
                break
            if p.conversation_id == t.conversation_id or p.question is None:
                continue
            s = similarity(p.question, t.question)
            if s >= CANDIDATE_SIM and (best is None or s > best[0]):
                best = (s, p)
        if best:
            out.append(Pair(best[1], t, False))
    return out


def rule_signals(pair: Pair) -> Signals:
    """The rule verdict on one pair (the plan's labeling table). Unknown text (after retention) gives no signal."""
    prev, turn = pair.prev, pair.turn
    if turn.retry_of and turn.retry_of == prev.request_id:
        return Signals(repeat=True)
    if prev.question is None or turn.question is None:
        return Signals()
    sim = similarity(prev.question, turn.question)
    repeat = _norm(prev.question) == _norm(turn.question) or sim >= REPEAT_SIM
    if not pair.same_conversation:
        return Signals(repeat=repeat)
    negative = bool(NEGATIVE.search(turn.question))
    rephrase = False
    if not repeat and turn.created_at - prev.created_at <= WINDOW:
        if prev.outcome != "answered":
            rephrase = sim >= RETRY_SIM
        else:
            rephrase = sim >= REPHRASE_SIM and conditions(turn.question) >= conditions(prev.question)
    return Signals(repeat=repeat, rephrase=rephrase, negative=negative)


def assemble(turns: list[Turn], judged: dict[tuple[str, str], Signals], *, now: datetime) -> list[TurnRow]:
    """Per-turn rows from pair verdicts (rule or LLM), the abandon signal and each conversation's label."""
    convs = conversations(turns)
    later: dict[str, list[tuple[Pair, Signals]]] = {}
    for p in pairs(turns):
        if p.key in judged:
            later.setdefault(p.turn.request_id, []).append((p, judged[p.key]))
    rows: list[TurnRow] = []
    for conv in convs.values():
        drafts = []
        for i, t in enumerate(conv):
            found = later.get(t.request_id, [])
            same = [(p, s) for p, s in found if p.same_conversation]
            repeat_of = next((p.prev.request_id for p, s in sorted(found, key=lambda x: not x[0].same_conversation)
                              if s.repeat), None)
            rephrase_of = next((p.prev.request_id for p, s in same if s.rephrase), None)
            negative = any(s.negative for _, s in same) if i > 0 else None
            abandon = None
            if i == len(conv) - 1 and now - t.created_at >= OPEN_WINDOW:
                abandon = t.outcome in BAD_OUTCOMES
            drafts.append((t.request_id, repeat_of, rephrase_of, negative, abandon))
        bad = any(d[1] or d[3] or d[4] for d in drafts)
        label = "bad" if bad else "suspect" if any(d[2] for d in drafts) else "ok"
        rows += [TurnRow(*d, session_label=label) for d in drafts]
    return rows


def detect(turns: list[Turn], *, now: datetime) -> list[TurnRow]:
    """The rule detector over logged turns."""
    return assemble(turns, {p.key: rule_signals(p) for p in pairs(turns)}, now=now)


def load(session: Session, rows: list[TurnRow], *, source: str, run_id: str, model: str | None = None) -> int:
    """Write the rows to turn_quality, replacing the same source's earlier row of a turn (a rerun gives the same table).

    Side effects: merges rows into the session; the caller commits.
    """
    from kosis_store.log_models import TurnQuality

    for r in rows:
        session.merge(TurnQuality(source=source, run_id=run_id, model=model, **asdict(r)))
    return len(rows)


def read_tsv(path: Path) -> list[Turn]:
    """Turns from the operator question list export (request_id, created_at, conv, turn, outcome, ..., question)."""
    out = []
    with path.open(encoding="utf-8") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            at = datetime.fromisoformat(r["created_at"])
            out.append(Turn(r["request_id"], r["conv"], int(r["turn"]),
                            at if at.tzinfo else at.replace(tzinfo=timezone.utc), r.get("question") or None,
                            r["outcome"], r.get("retry_of") or None))
    return out


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m kosis_store.session_quality")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("detect")
    d.add_argument("--input", type=Path, required=True)
    d.add_argument("--out", type=Path, required=True)
    d.add_argument("--now", help="ISO time the data was read (UTC if no zone); default: now")
    ld = sub.add_parser("load")
    ld.add_argument("--file", type=Path, required=True)
    ld.add_argument("--source", choices=("rule", "llm"), required=True)
    ld.add_argument("--run-id", required=True)
    ld.add_argument("--model")
    args = ap.parse_args(argv)
    if args.cmd == "detect":
        now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
        now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        rows = detect(read_tsv(args.input), now=now)
        args.out.write_text("".join(json.dumps(asdict(r)) + "\n" for r in rows))
        print(f"{len(rows)} rows -> {args.out}")
        return 0
    from kosis_store.db import make_engine, session_scope

    rows = [TurnRow(**json.loads(line)) for line in args.file.read_text().splitlines() if line.strip()]
    with session_scope(make_engine()) as s:
        n = load(s, rows, source=args.source, run_id=args.run_id, model=args.model)
    print(f"{n} turn_quality rows ({args.source}, {args.run_id})")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
