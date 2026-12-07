"""Offline LLM judge for multi-turn session quality (T3-111, plans/T3-111.md). Not part of the service.

The same turn pairs as the rule detector (kosis_store.session_quality.pairs) go to Claude Sonnet 5.5 (12/7 decision:
the user's Claude API credit instead of the expired OpenAI key), effort low, with a JSON schema output. The model
answers three booleans per pair from the plan's labeling table; the conversation label and the abandon signal are put
together by code (session_quality.assemble), so the LLM only reads sentences. Answers are cached by prompt hash under
data/cache/session_quality/ (gitignored), so a rerun of the same data costs nothing. A refused pair (stop_reason
refusal after the server-side fallback) gives no signal and is counted.

    pip install anthropic   # not a service dependency
    ANTHROPIC_API_KEY=... python scripts/session_quality_llm.py --input qlog.tsv --out llm.jsonl \
        --pairs-out llm_pairs.jsonl [--now 2026-12-07T02:30:00]

Writes the per-turn rows (load them with `python -m kosis_store.session_quality load --source llm
--model claude-sonnet-5-5`) and the per-pair verdicts (for scoring). The masked questions are sent to the Anthropic API.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import anthropic

from kosis_store.session_quality import Pair, Signals, assemble, pairs, read_tsv

MODEL = "claude-sonnet-5-5"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["repeat", "rephrase", "negative"],
          "properties": {k: {"type": "boolean"} for k in ("repeat", "rephrase", "negative")}}
CACHE = Path(__file__).resolve().parents[1] / "data" / "cache" / "session_quality"

SYSTEM = """너는 통계 챗봇 대화 로그를 검수하는 사람이다. 사용자가 앞 질문 다음에 보낸 뒤 질문을 보고 세 가지를 판정한다.
- repeat: 뒤 질문이 앞 질문과 같은 질문을 다시 보낸 것이다(문장이 같거나 거의 같음, 새 대화에서 다시 물은 것 포함).
  같은 표를 다른 지역·연도로 묻는 이어 묻기는 repeat가 아니다.
- rephrase: 같은 것을 다른 말로 다시 묻거나, 앞 질문이 거절·되묻기·실패였을 때 같은 지표를 지역·연도·항목을 붙여 다시 묻는다.
  답을 받고 새 조건으로 이어 묻는 것("그럼 부산은?", "2004년에는?")은 rephrase가 아니다. repeat이면 rephrase는 false.
- negative: 뒤 질문이 앞 답에 대한 정정·불만이다("아니 그거 말고", "틀렸잖아", "왜 서울만 나와").
  질문 안에 부정어가 들어간 평범한 질문("늘었어 줄었어?", "없어?", "아니면 부산은?")은 negative가 아니다.
세 값을 JSON으로 답한다."""


def _prompt(p: Pair) -> str:
    gap = (p.turn.created_at - p.prev.created_at).total_seconds() / 60
    where = "같은 대화" if p.same_conversation else "다른 대화(새 대화를 열어 물음)"
    return (f"{where}, 간격 {gap:.1f}분\n앞 질문: {p.prev.question}\n앞 결과: {p.prev.outcome}\n"
            f"뒤 질문: {p.turn.question}")


def judge(client: anthropic.Anthropic, p: Pair, refused: list[tuple[str, str]]) -> Signals:
    """One pair's verdict (cached). Pairs without text get no signal; other-conversation pairs keep repeat only."""
    if p.prev.question is None or p.turn.question is None:
        return Signals(repeat=bool(p.turn.retry_of and p.turn.retry_of == p.prev.request_id))
    user = _prompt(p)
    key = hashlib.sha256(f"{MODEL}\n{SYSTEM}\n{user}".encode()).hexdigest()
    path = CACHE / f"{key}.json"
    if path.exists():
        out = json.loads(path.read_text())
    else:
        r = client.beta.messages.create(
            model=MODEL, max_tokens=2000, system=SYSTEM, messages=[{"role": "user", "content": user}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        if r.stop_reason == "refusal":
            refused.append(p.key)
            return Signals()
        out = json.loads(next(b.text for b in r.content if b.type == "text"))
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out))
    repeat = bool(out.get("repeat"))
    if not p.same_conversation:
        return Signals(repeat=repeat)
    return Signals(repeat=repeat, rephrase=bool(out.get("rephrase")) and not repeat, negative=bool(out.get("negative")))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--pairs-out", type=Path, required=True)
    ap.add_argument("--now")
    args = ap.parse_args(argv)
    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    now = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
    turns = read_tsv(args.input)
    client = anthropic.Anthropic()
    refused: list[tuple[str, str]] = []
    judged = {p.key: judge(client, p, refused) for p in pairs(turns)}
    args.pairs_out.write_text("".join(json.dumps({"prev": k[0], "turn": k[1], **asdict(s)}) + "\n"
                                      for k, s in judged.items()))
    rows = assemble(turns, judged, now=now)
    args.out.write_text("".join(json.dumps(asdict(r)) + "\n" for r in rows))
    print(f"{len(judged)} pairs judged ({len(refused)} refused, no signal), {len(rows)} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
