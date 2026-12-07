"""T3-110 side-effect set: >=10 cases per failure type the PR targets (6 categories, 70 cases).

    PYTHONPATH=.:src:vendor/phase2/src:<phase1>:<phase1>/src uv run python -m evals.qa_t3110_side --stage <name>

Each turn records outcome, answer, tools called, LLM calls/tokens (chat spans), latency, and code-graded errors.
Golden numbers were read from data/values/*.parquet on 2026-12-06 (1B8000H, 1B81A23, 1B81A21).
"""

from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime
from pathlib import Path

OUT_ROOT = Path(__file__).resolve().parent / "reports"
A, R, C = "answered", "refused", "clarify"
ANY = (A, R, C)

# 101_DT_1B8000H 2023 by 시도: 서울 부산 대구 인천 광주 대전 울산 세종 경기 강원 충북 충남 전북 전남 경북 경남 제주
BIRTH23 = [39456, 12866, 9410, 13659, 6172, 7194, 5082, 2761, 68817, 6688, 7580, 9436, 6622, 7828, 10186, 13049, 3222]
DEATH23 = [51446, 26303, 16556, 18242, 8866, 8677, 6076, 1595, 74949, 14224, 13463, 18781, 17201, 19786, 25283, 26386, 4677]
MARR23 = [36324, 10303, 8150, 11621, 5169, 5212, 4274, 1705, 54221, 5494, 6212, 8264, 5483, 6157, 8128, 10232, 2614]
DIV23 = [12397, 5452, 3931, 6243, 2399, 2471, 2060, 569, 24833, 2961, 3255, 4429, 3420, 3517, 4870, 6471, 1493]
DIV22 = [13174, 5523, 3675, 6045, 2360, 2492, 2165, 546, 24864, 3117, 3271, 4527, 3377, 3565, 4911, 6530, 1564]
TFR23 = [0.552, 0.664, 0.702, 0.694, 0.706, 0.787, 0.814, 0.971, 0.766, 0.893, 0.886, 0.842, 0.78, 0.972, 0.86, 0.799,
         0.827]
GLUE = r"\d\s?(?:가임여자|해당\s?연령)|명명|1명당 명|천명당입니다|천명당이"  # a unit string glued as it is


def T(q, outcome=A, nums=(), ranges=(), contains=(), forbid=(), not_nums=(), max_nums=None):
    return {"question": q, "expect": {"outcome": [outcome] if isinstance(outcome, str) else list(outcome),
            "nums": list(nums), "ranges": [list(r) for r in ranges], "contains": list(contains), "forbid": list(forbid),
            "not_nums": list(not_nums), "max_nums": max_nums}}


CASES = [
    # listing: "<분류>별" (R1 / #33-2·3) and nearby phrasings that must not change
    ("L01", "listing", [T("2023년 시도별 출생아 수", nums=BIRTH23)]),
    ("L02", "listing", [T("2023년 시도별 사망자 수", nums=DEATH23)]),
    ("L03", "listing", [T("2022년 시도별 이혼 건수", nums=DIV22)]),
    ("L04", "listing", [T("2023년 시도별 합계출산율", nums=TFR23)]),
    ("L05", "listing", [T("지역별 2023년 혼인 건수 알려줘", nums=MARR23)]),
    ("L06", "listing", [T("2015~2023년 시도별 출생아 수 추이", nums=[438420, 230028], max_nums=80)]),
    ("L07", "listing", [T("시도별 출생아 수 변화", max_nums=80)]),
    ("L08", "listing", [T("2023년 시도별 출생아 수 비교해줘", nums=[68817, 2761])]),
    ("L09", "listing", [T("2023년 시군구별 출생아 수", ANY, max_nums=400)]),
    ("L10", "listing", [T("2023년 서울 출생아 수", nums=[39456], max_nums=6)]),  # control: no 별
    ("L11", "listing", [T("2023년 성별 사망자 수", ANY)]),  # a non-regional 별
    ("L12", "listing", [T("2023년 출생아 수 시도별로 보여줘", nums=BIRTH23)]),
    # unit (R5 / #33-1)
    ("U01", "unit", [T("2023년 강남구 출생아 수", nums=[2296], forbid=[GLUE])]),  # 1B81A23
    ("U02", "unit", [T("2023년 강남구 합계출산율", nums=[0.558], forbid=[GLUE])]),
    ("U03", "unit", [T("2023년 수원시 출생아 수", nums=[5940], forbid=[GLUE])]),
    ("U04", "unit", [T("2023년 해운대구 합계출산율", nums=[0.652], forbid=[GLUE])]),
    ("U05", "unit", [T("2023년 전국 조출생률", nums=[4.5], forbid=[GLUE])]),  # 천명당
    ("U06", "unit", [T("2023년 조혼인율", nums=[3.8], forbid=[GLUE])]),
    ("U07", "unit", [T("2023년 서울 조이혼율", nums=[1.3], forbid=[GLUE])]),
    ("U08", "unit", [T("2023년 30~34세 연령별 출산율", nums=[66.7], forbid=[GLUE])]),  # 1B81A21 rate-only unit
    ("U09", "unit", [T("2023년 25~29세 여성 출산율", nums=[21.4], forbid=[GLUE])]),
    ("U10", "unit", [T("2030년 서울 출생아 수", (A, R), forbid=[GLUE])]),  # projection in 천명 (F01)
    ("U11", "unit", [T("2023년 세종 자연증가율", nums=[3.0], forbid=[GLUE])]),
    # place: "거기" = the previous answer's place (R3 / #120-2)
    ("P01", "place", [T("2023년 시도별 혼인 건수 중 가장 많은 곳은?", nums=[54221]), T("거기 이혼 건수는?", nums=[24833])]),
    ("P02", "place", [T("2023년 시도별 혼인 건수 중 가장 많은 곳은?", nums=[54221]), T("거기 조혼인율은?", (A, R), nums=[4.0])]),
    ("P03", "place", [T("2023년 시도별 혼인 건수 중 가장 많은 곳은?", nums=[54221]),
                      T("거기 고용률은?", ANY, not_nums=[54221])]),  # not in the measure vocabulary
    ("P04", "place", [T("2023년 출생아 수가 가장 적은 시도는?", nums=[2761]), T("거기 사망자 수는?", nums=[1595])]),
    ("P05", "place", [T("2023년 서울 출생아 수", nums=[39456]), T("거기 사망자 수는?", nums=[51446])]),
    ("P06", "place", [T("2023년 대구 사망자 수", nums=[16556]), T("그곳 출생아 수는?", nums=[9410])]),
    ("P07", "place", [T("2023년 제주 혼인 건수", nums=[2614]), T("그 지역 이혼 건수는?", nums=[1493])]),
    ("P08", "place", [T("2023년 혼인 건수가 가장 많은 시도는?", nums=[54221]), T("거기 합계출산율은?", nums=[0.766])]),
    ("P09", "place", [T("2023년 부산 이혼 건수", nums=[5452]), T("거기는 혼인 건수가 얼마야?", nums=[10303])]),
    ("P10", "place", [T("2023년 사망자 수가 가장 많은 시도는?", nums=[74949]), T("거기 출생아 수는?", nums=[68817])]),
    ("P11", "place", [T("2023년 시도별 출생아 수", nums=BIRTH23[:3]), T("거기 사망자 수는?", ANY)]),  # no single place
    # dangling: first turn pointing back (R4 / #120-1)
    ("D01", "dangling", [T("그거 얼마야?", C)]),
    ("D02", "dangling", [T("작년 거랑 비교해줘", C)]),
    ("D03", "dangling", [T("이거 보여줘", C)]),
    ("D04", "dangling", [T("저거랑 비교하면 어때?", C)]),
    ("D05", "dangling", [T("그것도 알려줘", C)]),
    ("D06", "dangling", [T("방금 발표된 고용률 알려줘", (A, R))]),
    ("D07", "dangling", [T("그때 실업률은?", (A, R))]),
    ("D08", "dangling", [T("아까 말한 2023년 전국 출생아 수", nums=[230028])]),
    ("D09", "dangling", [T("그거 말고 2023년 서울 출생아 수", nums=[39456])]),
    ("D10", "dangling", [T("2023년 거제시 출생아 수", ANY)]),
    ("D11", "dangling", [T("방금 본 2023년 혼인 건수 다시 알려줘", nums=[193657])]),
    ("D12", "dangling", [T("그거 고용률이랑 비교해줘", ANY)]),
    # big: large reads (M2-1 input too long)
    ("B01", "big", [T("2023년 시도별 혼인 건수", nums=MARR23)]),
    ("B02", "big", [T("2023년 시도별 이혼 건수", nums=DIV23)]),
    ("B03", "big", [T("2021년부터 2023년까지 시도별 혼인 건수", ANY, nums=MARR23[:2])]),
    ("B04", "big", [T("2023년 시도별 월별 출생아 수", ANY)]),
    ("B05", "big", [T("2023년 시군구별 혼인 건수", ANY)]),
    ("B06", "big", [T("2023년 시도별 연령별 사망자 수", ANY)]),
    ("B07", "big", [T("2023년 시도별 성별 사망자 수", ANY)]),
    ("B08", "big", [T("2023년 시도별 조혼인율", nums=[3.9, 4.4])]),
    ("B09", "big", [T("2023년 시도별 자연증가건수", nums=[1166])]),
    ("B10", "big", [T("2022년과 2023년 시도별 출생아 수", ANY, nums=[39456, 42602])]),
    # shape: ranking, difference, ratio, extremes (AGENT_SHAPE_CHECK)
    ("S01", "shape", [T("2023년 결혼 많이 한 지역 top3", nums=[54221, 36324, 11621])]),
    ("S02", "shape", [T("2023년 출생아 수 상위 5개 시도", nums=[68817, 39456, 13659, 13049, 12866])]),
    ("S03", "shape", [T("2023년 이혼 건수 상위 3개 시도", nums=[24833, 12397, 6471])]),
    ("S04", "shape", [T("2023년 경기도 출생아 수는 서울보다 몇 명 많아?", nums=[29361])]),
    ("S05", "shape", [T("2022년 혼인 건수 대비 이혼 건수 비율은?", nums=[48.64])]),
    ("S06", "shape", [T("2023년 서울 출생아 수는 전국의 몇 %야?", ranges=[(17.1, 17.2)])]),
    ("S07", "shape", [T("2023년 출생아 수가 가장 많은 시도는?", nums=[68817], contains=["경기"])]),
    ("S08", "shape", [T("2023년 사망자 수가 가장 적은 시도는?", nums=[1595], contains=["세종"])]),
    ("S09", "shape", [T("2015년과 2023년 합계출산율 차이는?", nums=[0.518])]),
    ("S10", "shape", [T("2023년 시도별 출생아 수와 사망자 수를 비교해서 자연증가가 가장 큰 곳은?", nums=[1166], contains=["세종"])]),
    ("S11", "shape", [T("2023년 65세 이상 고령인구 비율", ranges=[(18.0, 19.6)])]),
]

NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")


def numbers(text: str) -> list[float]:
    return [float(m.replace(",", "")) for m in NUMBER.findall(text)]


def has_number(found, want) -> bool:
    places = len(repr(want).split(".")[1]) if isinstance(want, float) else 0
    return any(round(abs(x), places) == round(abs(want), places) for x in found)


def grade(expect: dict, result: dict) -> list[str]:
    answer = (result.get("answer") or "").split("출처:")[0]  # the source line's link has digits of its own
    found = numbers(answer)
    errors = []
    if result.get("outcome") not in expect["outcome"]:
        errors.append(f"outcome:{result.get('outcome')}")
    if result.get("outcome") == A:  # numbers are graded only on an answer
        errors += [f"missing_number:{n}" for n in expect["nums"] if not has_number(found, n)]
        errors += [f"out_of_range:{lo}-{hi}" for lo, hi in expect["ranges"] if not any(lo <= x <= hi for x in found)]
        errors += [f"missing_text:{t}" for t in expect["contains"] if t not in answer]
    errors += [f"forbidden:{p}" for p in expect["forbid"] if re.search(p, answer)]
    errors += [f"stale_number:{n}" for n in expect["not_nums"] if has_number(found, n)]
    if expect["max_nums"] is not None and len(found) > expect["max_nums"]:
        errors.append(f"too_many_numbers:{len(found)}")
    return errors


def run(stage: str, only: list[str] | None) -> Path:
    from backend.app.main import build_agent
    from evals.runners.agent import tracing, turn_record
    from kosis_agent.graph.state import chat_result
    from kosis_agent.observability.tracing import agent_turn

    graph = build_agent()
    provider, memory = tracing("qa_side")
    tracer = provider.get_tracer("kosis-agent")
    out = OUT_ROOT / f"{datetime.now():%Y%m%d-%H%M%S}-{stage}"
    out.mkdir(parents=True)
    stamp, rows = int(time.time()), []
    with (out / "results.jsonl").open("w", encoding="utf-8") as f:
        for sid, cat, turns in CASES:
            if only and sid not in only:
                continue
            thread = f"side-{sid}-{stamp}"
            for i, turn in enumerate(turns, 1):
                memory.clear()
                row = {"sid": sid, "category": cat, "turn": i, "question": turn["question"]}
                state, error = {}, None
                with agent_turn(tracer, thread, i - 1, None) as (_root, spans):
                    try:
                        state = graph.invoke({"messages": [("user", turn["question"])]},
                                             {"configurable": {"thread_id": thread}, "callbacks": [spans]})
                    except Exception as e:  # noqa: BLE001 - a failed turn is graded, the run goes on
                        error = f"{type(e).__name__}: {e}"
                rec = turn_record(list(memory.get_finished_spans()), "", error)
                if error is None:
                    result = chat_result(state).model_dump(mode="json")
                    errors = grade(turn["expect"], result)
                    row |= {"outcome": result.get("outcome"), "answer": result.get("answer"),
                            "resolved": result.get("resolved_question"), "table_key": result.get("table_key"),
                            "trace": result.get("trace")}
                else:
                    errors, row["error"] = ["run_failure"], error
                row |= {k: rec[k] for k in ("latency_ms", "llm_calls", "input_tokens", "output_tokens",
                                            "tokens_by_model", "retried")}
                row |= {"tools": [c["name"] for c in rec["calls"]],
                        "tool_errors": [c["name"] for c in rec["calls"] if c["status"] == "error"],
                        "errors": errors, "passed": not errors}
                rows.append(row)
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                print(f"{sid}-{i} {row['latency_ms'] / 1000:.1f}s llm={row['llm_calls']} "
                      f"{'PASS' if not errors else 'FAIL ' + ','.join(errors)[:120]}", flush=True)
    provider.force_flush()
    print(f"{sum(r['passed'] for r in rows)}/{len(rows)} passed -> {out}", flush=True)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--stage", required=True)
    p.add_argument("--only", nargs="*")
    a = p.parse_args()
    run(a.stage, a.only)
