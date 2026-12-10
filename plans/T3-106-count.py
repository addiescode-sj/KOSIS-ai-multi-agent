"""T3-106 (4): read-only count of what reading lower-level region names without 시/군/구 would add (no code changed).

Reads data/tables.jsonl one line at a time (class labels, deduplicated), data/sigungu.json (name -> 시도 list),
data/index/*.table_index.json one file at a time (codes + parents) and the golden question files (small).

    python -X utf8 plans/T3-106-count.py > plans/T3-106-count.out
"""
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REGION_AXIS = re.compile(r"행정구역|시도|시군구|지역|권역")  # phase 1 prepare/index.py _REGION_AXIS (+권역 of confidence)
SIDO_SUFFIX = re.compile(r"(특별자치시|특별자치도|특별시|광역시|도)$")  # shared/patterns.py REGION_SUFFIX
LOWER_SUFFIX = re.compile(r"(시|군|구)$")
SIDO = {"서울특별시", "부산광역시", "대구광역시", "인천광역시", "광주광역시", "대전광역시", "울산광역시", "세종특별자치시",
        "경기도", "강원도", "강원특별자치도", "충청북도", "충청남도", "전라북도", "전북특별자치도", "전라남도", "경상북도",
        "경상남도", "제주특별자치도", "제주도", "전남광주통합특별시"}
SIDO_SHORT = {SIDO_SUFFIX.sub("", s) for s in SIDO} | {"충북", "충남", "전북", "전남", "경북", "경남", "제주", "강원", "경기"}


def short_of(label: str) -> str | None:
    core = re.sub(r"\s*\(.*?\)\s*$", "", label.strip().lstrip("-").strip())
    if core in SIDO or not LOWER_SUFFIX.search(core):
        return None
    s = LOWER_SUFFIX.sub("", core)
    return s if len(s) >= 2 and re.fullmatch(r"[가-힣]+", s) else None


sigungu = json.loads((DATA / "sigungu.json").read_text(encoding="utf-8"))
multi_sido = {name for name, sidos in sigungu.items() if len(sidos) >= 2}

tables_with_region = tables_gain = forms_gain = 0
shorts_all: collections.Counter = collections.Counter()
amb_P = collections.Counter()  # one short, two different labels (춘천시/춘천군, 광주시/광주군)
amb_S = collections.Counter()  # a short that is also a 시도's short (광주: 광주광역시 + 광주시)
clash_other = collections.Counter()  # a short equal to / inside a label of another category of the table
tables_P = tables_S = tables_D = 0
table_shorts: dict[str, set[str]] = {}
with open(DATA / "tables.jsonl", encoding="utf-8") as f:
    for line in f:
        r = json.loads(line)
        key = r["info"]["key"]
        region = [c for c in r.get("classes") or [] if REGION_AXIS.search(c["name"])]
        if not region:
            continue
        tables_with_region += 1
        others = [x for c in r["classes"] if c not in region for x in c["labels"]] + list(r.get("items") or [])
        got: dict[str, set[str]] = collections.defaultdict(set)
        for c in region:
            for label in c["labels"]:
                if (s := short_of(label)) is not None:
                    got[s].add(label.strip())
        if not got:
            continue
        tables_gain += 1
        forms_gain += len(got)
        table_shorts[key] = set(got)
        shorts_all.update(list(got))
        p = s_ = d = False
        for s, labels in got.items():
            if len(labels) >= 2:
                amb_P[s] += 1
                p = True
            if s in SIDO_SHORT:
                amb_S[s] += 1
                s_ = True
            if any(s in re.sub(r"\s+", "", o) for o in others):
                clash_other[s] += 1
            if any(lab in multi_sido for lab in labels):
                d = True
        tables_P += p
        tables_S += s_
        tables_D += d

# identical labels under different parents, exactly, in the tables that have an index (codes + parents)
D_exact = collections.Counter()
index_tables = index_D = 0
for path in sorted((DATA / "index").glob("*.table_index.json")):
    idx = json.loads(path.read_text(encoding="utf-8"))["index"]
    index_tables += 1
    hit = False
    for axis in idx["axes"]:
        if not REGION_AXIS.search(axis[0]):
            continue
        by_short = collections.defaultdict(set)
        for code, label in axis[2]:
            if (s := short_of(label)) is not None:
                by_short[s].add(code)
        for s, codes in by_short.items():
            labels = {dict(axis[2])[c].strip() for c in codes}
            if len(codes) > len(labels):  # the same label more than once (different parents)
                D_exact[s] += 1
                hit = True
    index_D += hit
    del idx

# golden questions: new shorts said in a question of a table that has them (2-character: at a word's start only)
said = []
for name in ("e2e_golden_calc.jsonl", "calculation_golden.jsonl"):
    path = ROOT / "evals/datasets" / name
    if not path.exists():
        continue
    for line in path.read_text(encoding="utf-8").splitlines():
        c = json.loads(line)
        key, q = c.get("table_key"), c.get("question") or ""
        for s in sorted(table_shorts.get(key, ())):
            pat = rf"(?<![가-힣]){re.escape(s)}" if len(s) == 2 else re.escape(s)
            if re.search(pat, q) and not re.search(rf"{re.escape(s)}(시|군|구)", q):
                said.append((name, c.get("qid"), key, s, q[:80]))

print(f"region tables {tables_with_region} / 2364; tables gaining short forms {tables_gain}; short forms (per table) {forms_gain}; "
      f"distinct shorts {len(shorts_all)}")
print(f"P one short -> two labels: tables {tables_P}, shorts {len(amb_P)}; top {amb_P.most_common(15)}")
print(f"S short = a 시도 short: tables {tables_S}, shorts {len(amb_S)}; {amb_S.most_common(15)}")
print(f"D same name in several 시도 (sigungu.json): tables {tables_D}; names {len(multi_sido)} e.g. {sorted(multi_sido)[:15]}")
print(f"D exact (index files {index_tables}, tables with it {index_D}): {D_exact.most_common(15)}")
print(f"clash with another category/item of the table: shorts {len(clash_other)}; top {clash_other.most_common(20)}")
print(f"golden questions saying a new short without 시/군/구: {len(said)}")
for row in said:
    print("  ", row)
