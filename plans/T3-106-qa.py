"""T3-106: the QA question and made-up-style place questions through phase 1 (gold table given, no search, no agent),
three times each, with the service settings (.env / shell through backend.app.config). Prints the facts each answer
cites, so 춘천시 285,234 · 나주시 117,076 can be checked by eye.

    $env:STAT_REGION_SHORT="off"; python -X utf8 plans/T3-106-qa.py
    $env:STAT_REGION_SHORT="on";  python -X utf8 plans/T3-106-qa.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(ROOT / "vendor/phase2/src"), str(ROOT / "vendor/phase1"),
                str(ROOT / "vendor/phase1/src")]
from kosis_agent.envfile import load_env_file  # noqa: E402

load_env_file(None)
from backend.app.config import stat_llm, stat_policy  # noqa: E402
from kosis_chat.api import summarize_stats_run  # noqa: E402

TABLE = "101_DT_1B040A3"
QUESTIONS = ("2025년 광주 춘천 나주 인구수 비교해줘",  # the QA question (three places)
             "2025년 춘천 인구수 알려줘",  # one place
             "2025년 원주와 춘천 인구 비교해줘",  # two places
             "2025년 경기 광주 인구수 알려줘")  # a region above said
policy = stat_policy()
print("region_short:", None if policy is None else policy.region_short)
for question in QUESTIONS:
    for n in range(3):
        try:
            stat = summarize_stats_run(question, [TABLE], llm=stat_llm(), policy=policy)
            a = stat.answer
            print(f"[{n + 1}] {question}\n    {a.outcome}: {a.text or (a.refusal.message if a.refusal else '')}"
                  + (f"\n    되묻기: {a.clarify_options}" if a.clarify_options else ""))
        except Exception as exc:  # noqa: BLE001
            print(f"[{n + 1}] {question}\n    error {type(exc).__name__}: {str(exc)[:200]}")
