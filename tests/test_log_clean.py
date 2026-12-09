"""T3-122 (KOS-167): cleaning, failure types, latency and the personal-data re-check, on PostgreSQL built by the
migrations (plans/T3-122.md option A). Made-up rows only.

- clean_counts: a failed turn asked again (user / reconnect) and a double submit are left out, once each
- failure_types: each KOS-167 rule against hand labels, several per question allowed
- failure_by_stage, latency_buckets, latency_tail on the cleaned turns
- the SQL twins agree with Python: _norm_sql with session_quality._norm, PII_SQL with masking.mask
"""

from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from kosis_store.db import session_scope
from kosis_store.log_metrics import PII_SQL, SLOW_MS, MetricFilter, _norm_sql, pii_recheck, query
from kosis_store.log_models import RequestLog, TurnQuality
from kosis_store.masking import mask
from kosis_store.service_models import Feedback
from kosis_store.session_quality import _norm

ROOT = Path(__file__).resolve().parents[1]
PG_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
D20, TODAY = date(2026, 11, 20), date(2026, 11, 23)
T0 = datetime(2026, 11, 20, 1, 0, tzinfo=timezone.utc)  # 10:00 KST
R = {n: f"{n:02d}" * 16 for n in range(1, 30)}


@pytest.fixture
def migrated():
    if not PG_URL:
        pytest.skip("TEST_DATABASE_URL is not set (PostgreSQL integration test)")
    from alembic import command
    from alembic.config import Config

    engine = create_engine(PG_URL)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", PG_URL)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield engine
    command.downgrade(cfg, "base")
    engine.dispose()


def _turn(n, outcome="answered", *, conv=None, idx=0, sec=0, q=None, latency=5_000, reason=None, stage=None,
          retry_of=None, retry_kind=None, internal=False):
    return RequestLog(request_id=R[n], conversation_id=conv or f"c{n}", turn_index=idx, outcome=outcome,
                      reason_code=reason or ("no_period" if outcome == "refused" else None), failed_stage=stage,
                      is_internal=internal, is_member=False, created_at=T0 + timedelta(minutes=n, seconds=sec),
                      question=None if internal else (q or f"질문 {n}"), question_len=4, latency_ms=latency,
                      retry_of=retry_of and R[retry_of], retry_kind=retry_kind)


def _fb(n, value, category):
    ts = T0 + timedelta(hours=1)
    return Feedback(id=uuid.uuid4(), request_id=R[n], value=value, category=category, reason=None, created_at=ts,
                    updated_at=ts)


def _seed(engine):
    with session_scope(engine) as s:
        s.add_all([
            _turn(1, "error", stage="stat"), _turn(2, retry_of=1, retry_kind="user"),  # 다시 시도 after an error
            _turn(3, "error", stage="agent"), _turn(4, retry_of=3, retry_kind="auto"),  # the front server reconnected
            _turn(5, "aborted", conv="d", idx=0, q="2023년 서울 인구?"),  # sent twice: the first is the duplicate
            _turn(6, conv="d", idx=1, sec=-55, q="2023년 서울 인구"),  # 5 s after turn 5 (minute 6 - 55 s)
            _turn(7, "refused", reason="no_item"),  # not_found + a thumbs-down: refusal_error too
            _turn(8),  # wrong_number
            _turn(9),  # wrong_table
            _turn(10, "refused", conv="e", idx=0, reason="out_of_scope"),  # re-asked and answered: refusal_error
            _turn(11, conv="e", idx=1),
            _turn(12, latency=SLOW_MS + 1),  # slow
            _turn(13, latency=SLOW_MS),  # on the line: not slow
            _turn(14, "error", stage="search", latency=900),  # error + not_found
            _turn(15),  # hard only: needs_review
            _turn(16, "refused", reason="no_period"),  # a plain refusal: no label
            _turn(17, internal=True),  # harness: not counted
        ])
        s.flush()
        s.add_all([_fb(7, "down", "wrong_table"), _fb(8, "down", "wrong_number"), _fb(9, "down", "wrong_table"),
                   _fb(15, "down", "hard"), _fb(11, "up", "accurate_number")])
        s.add(TurnQuality(request_id=R[11], source="rule", rephrase_of=R[10], session_label="suspect", run_id="t"))


@pytest.mark.postgres
def test_cleaning_and_failure_types_match_hand_labels(migrated):
    _seed(migrated)
    flt = MetricFilter(D20, D20).check(TODAY)
    with session_scope(migrated) as s:
        clean = query(s, "clean_counts", flt)[0]
        types = {r["failure_type"]: r["n"] for r in query(s, "failure_types", flt)}
        stages = {r["stage"]: r["n"] for r in query(s, "failure_by_stage", flt)}
        buckets = {r["bucket"]: r["n"] for r in query(s, "latency_buckets", flt)}
        tail = query(s, "latency_tail", flt)[0]
    assert clean == {"turns": 16, "user_retry_dup": 1, "auto_retry_dup": 1, "double_submit": 1, "kept": 13}
    assert types == {"not_found": 2, "wrong_table": 2, "wrong_number": 1, "refusal_error": 2, "slow": 1, "error": 1,
                     "needs_review": 1}  # turn 7 is not_found, wrong_table and refusal_error at once
    assert stages == {"search": 1}  # turns 1 and 3 were asked again: their retries stand for them
    assert buckets == {"5-10s": 10, "20-30s": 1, "30-60s": 1}  # 12 finished turns (the error turn has no latency here)
    assert tail["slow"] == 1 and tail["p50"] == 5_000


@pytest.mark.postgres
def test_internal_rows_and_other_days_stay_out(migrated):
    _seed(migrated)
    with session_scope(migrated) as s:
        with_internal = query(s, "clean_counts", MetricFilter(D20, D20, include_internal=True).check(TODAY))[0]
        next_day = query(s, "clean_counts", MetricFilter(date(2026, 11, 21), date(2026, 11, 21)).check(TODAY))[0]
    assert with_internal["turns"] == 17 and with_internal["kept"] == 14
    assert next_day == {"turns": 0, "user_retry_dup": 0, "auto_retry_dup": 0, "double_submit": 0, "kept": 0}


SAMPLES = ["2023년 서울 인구?", " 2023 년 서울  인구 ", "출생아 수 \"알려줘\"!", "Busan, 2020~2023.", "인구'수'"]


@pytest.mark.postgres
def test_sql_norm_is_session_quality_norm(migrated):
    with migrated.connect() as conn:
        for sample in SAMPLES:
            assert conn.execute(text(f"SELECT {_norm_sql(':s')}"), {"s": sample}).scalar() == _norm(sample)


PII = ["제 번호는 010-1234-5678이에요", "메일 qa.test@example.com 로 주세요", "주민번호 900101-1234567",
       "카드 1234-5678-9012-3456", "사무실 02-123-4567", "01098765432로 연락"]
CLEAN = ["2023년 서울 인구 9,386,034명", "2015~2023년 출생아 수", "101_DT_1B040A3 표", "합계출산율 0.721",
         "인구 51325329명", "[전화번호] 또는 [이메일]"]


@pytest.mark.postgres
def test_sql_patterns_flag_what_masking_masks(migrated):
    with migrated.connect() as conn:
        def hit(sample):
            return any(conn.execute(text("SELECT :s ~ :rx"), {"s": sample, "rx": rx}).scalar() for rx in PII_SQL.values())

        for sample in PII:
            assert mask(sample) != sample and hit(sample), sample
        for sample in CLEAN:
            assert mask(sample) == sample and not hit(sample), sample


@pytest.mark.postgres
def test_pii_recheck_counts_text_that_got_through(migrated):
    with session_scope(migrated) as s:
        s.add_all([_turn(1, q="연락처 010-1234-5678"), _turn(2, q=mask("연락처 010-1234-5678")), _turn(3)])
    with session_scope(migrated) as s:
        rows = pii_recheck(s, MetricFilter(D20, D20).check(TODAY))
    hits = {(r["col"], r["pattern"]): r["n"] for r in rows if r["n"]}
    assert hits == {("request_logs.question", "phone"): 1}
    assert len(rows) == 6 * len(PII_SQL)  # every free-text column, every pattern, zeros included
