"""Metric definitions over the user log (plans/T3-36.md, T3-49, docs/log-schema.md 6·14): the one place they are written.

Every metric reads two common tables, so the filter is written once:
- `turns`: request_logs in the KST date range of the filter, for all users / members / guests, harness and team
  traffic left out unless asked for.
- `last_feedback`: the feedback table (POST /feedback, T3-55), one row per answer: a second press replaces the first
  in place (POL-007), so the row is the last value the server received. Joined to `turns`; the date, member flag and
  internal flag are the question's, so "all" = members + guests. `category` is read AS `choice` (the result keys stay).
  Feedback screen events in ui_events are accepted for old clients only and are not read here.

PostgreSQL only (DISTINCT ON, percentile_cont). Dates are KST; the range is turned into UTC times [start, end) so the
created_at index is used. Numbers are computed here; screens and BI tools only read the results.
Per-step latency and tokens per model are Prometheus queries (docs/log-schema.md 10), not SQL here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.orm import Session

KST = ZoneInfo("Asia/Seoul")
MAX_DAYS = 90  # FEAT-043: the screen looks back 90 days at most
TOP_TABLES = 20
User = Literal["all", "member", "guest"]

_TURNS = """turns AS (
    SELECT * FROM request_logs
    WHERE created_at >= :start AND created_at < :end
      AND (:include_internal OR NOT is_internal)
      AND (:user = 'all' OR is_member = (:user = 'member'))
)"""
_LAST_FEEDBACK = """fb AS (
    SELECT request_id, value, category AS choice, reason FROM feedback
), last_feedback AS (
    SELECT t.*, fb.value, fb.choice, fb.reason AS feedback_reason FROM fb JOIN turns t USING (request_id)
)"""
_DAY = "(created_at AT TIME ZONE 'Asia/Seoul')::date"
# Response times only for turns that ran to the end: an aborted turn stops when the user leaves (too short) and an
# error turn stops at the exception, so both would pull the percentiles down.
_FINISHED = "outcome NOT IN ('aborted', 'error')"
_FAILED_OUTCOMES = "('error', 'failed', 'aborted')"  # a retry of these is "다시 시도" after a failure (T3-68)
_USER_RETRY = "t.retry_of IS NOT NULL AND t.retry_kind IS DISTINCT FROM 'auto'"  # T3-68: the button, not a reconnect

# ---- T3-122 (KOS-167): cleaning and failure types, computed when read (plans/T3-122.md option A)
SLOW_MS = 30_000  # a finished answer slower than this is "slow" (the 12/9 production p95 was 31.3 s)
DOUBLE_SUBMIT_S = 10  # the same sentence sent again in the same conversation within this many seconds


def _norm_sql(col: str) -> str:
    """SQL twin of kosis_store.session_quality._norm: no spaces or ?!.,~"' and lower case."""
    return f"lower(regexp_replace({col}, '[[:space:]?!.,~\"'']', '', 'g'))"


# dup: turns that would count one question twice. A failed turn the user (or the front server's reconnect) asked again
# with retry_of: the retry stays, the failed one goes (user_retry / auto_retry). The earlier of two turns with the same
# sentence in a row within DOUBLE_SUBMIT_S (double_submit). clean = turns without dup.
_CLEAN = f"""retried AS (
    SELECT o.request_id,
           CASE WHEN bool_or(r.retry_kind IS DISTINCT FROM 'auto') THEN 'user_retry' ELSE 'auto_retry' END AS reason
    FROM turns o JOIN request_logs r ON r.retry_of = o.request_id
    WHERE o.outcome IN {_FAILED_OUTCOMES} GROUP BY o.request_id
), dup AS (
    SELECT request_id, reason FROM retried
    UNION ALL
    SELECT p.request_id, 'double_submit' FROM turns p
    JOIN turns t ON t.conversation_id = p.conversation_id AND t.turn_index = p.turn_index + 1
    WHERE p.question IS NOT NULL AND {_norm_sql('p.question')} = {_norm_sql('t.question')}
      AND t.created_at - p.created_at < interval '{DOUBLE_SUBMIT_S} seconds'
      AND p.request_id NOT IN (SELECT request_id FROM retried)
), clean AS (
    SELECT * FROM turns WHERE request_id NOT IN (SELECT request_id FROM dup)
)"""
# labels: (request_id, kind), several kinds per question allowed. The rules (KOS-167 types):
#   not_found      refused for no_item / unknown, or failed in search
#   wrong_table    last thumbs-down choice wrong_table          wrong_number  last thumbs-down choice wrong_number
#   refusal_error  a refusal with a thumbs-down, or a refusal re-asked (T3-111 rule rephrase/repeat) and then answered
#   slow           a finished answer over SLOW_MS               error         outcome error or failed
#   aborted        the user stopped it
#   needs_review   a thumbs-down that says only hard / other / nothing on an answer: a person reads it
_FAILURE_LABELS = f"""labels AS (
    SELECT request_id, 'not_found' AS kind FROM clean
    WHERE (outcome = 'refused' AND reason_code IN ('no_item', 'unknown')) OR failed_stage = 'search'
    UNION ALL
    SELECT c.request_id, 'wrong_' || substr(fb.choice, 7) FROM clean c JOIN fb USING (request_id)
    WHERE fb.value = 'down' AND fb.choice IN ('wrong_table', 'wrong_number')
    UNION ALL
    SELECT c.request_id, 'refusal_error' FROM clean c JOIN fb USING (request_id)
    WHERE c.outcome = 'refused' AND fb.value = 'down'
    UNION ALL
    SELECT c.request_id, 'refusal_error' FROM clean c
    JOIN turn_quality q ON q.source = 'rule' AND c.request_id IN (q.rephrase_of, q.repeat_of)
    JOIN request_logs n ON n.request_id = q.request_id AND n.outcome = 'answered'
    WHERE c.outcome = 'refused'
    UNION ALL
    SELECT request_id, 'slow' FROM clean WHERE {_FINISHED} AND latency_ms > {SLOW_MS}
    UNION ALL
    SELECT request_id, 'error' FROM clean WHERE outcome IN ('error', 'failed')
    UNION ALL
    SELECT request_id, 'aborted' FROM clean WHERE outcome = 'aborted'
    UNION ALL
    SELECT c.request_id, 'needs_review' FROM clean c JOIN fb USING (request_id)
    WHERE fb.value = 'down' AND (fb.choice IS NULL OR fb.choice IN ('hard', 'other')) AND c.outcome <> 'refused'
)"""


@dataclass(frozen=True)
class MetricFilter:
    """The common filter of the metric screen (FEAT-043): KST dates [start_day, end_day], users, internal traffic.

    include_internal: team and eval harness traffic (is_internal) together. Off by default; on, harness numbers mix
    into top tables and lists (their question text is never stored).
    """

    start_day: date
    end_day: date
    user: User = "all"
    include_internal: bool = False

    def check(self, today: date | None = None) -> MetricFilter:
        """Raise ValueError unless the range is a past range inside the last MAX_DAYS days (the screen's rule: the
        last complete day is yesterday). Returns self. Side effects: none."""
        today = today or datetime.now(KST).date()
        if self.user not in ("all", "member", "guest"):
            raise ValueError(f"user must be all, member or guest, not {self.user!r}")
        if self.start_day > self.end_day:
            raise ValueError("start_day is after end_day")
        if self.end_day >= today:
            raise ValueError("end_day must be yesterday or earlier (today is not complete)")
        if self.start_day < today - timedelta(days=MAX_DAYS):
            raise ValueError(f"start_day must be within the last {MAX_DAYS} days")
        return self

    def params(self) -> dict:
        start = datetime.combine(self.start_day, time(0), tzinfo=KST)
        end = datetime.combine(self.end_day, time(0), tzinfo=KST) + timedelta(days=1)
        return {"start": start, "end": end, "user": self.user, "include_internal": self.include_internal}


# name -> (SQL over the common tables, may it be split by day). With by_day the first column is `day` (KST date).
# {d} becomes "<day> AS day, " and {g} "GROUP BY day ORDER BY day" (both empty otherwise): one body, both shapes.
METRICS: dict[str, tuple[str, bool]] = {
    # -- summary tab (FEAT-044)
    "question_count": ("SELECT {d}count(*) AS n FROM turns {g}", True),
    # answered / refused / clarify / error (failed counted as error); aborted is not in the denominator, so the four
    # shares add up to 1. Leaving early is the abort rate of the usage tab.
    "outcome_ratio": ("""
        SELECT CASE WHEN outcome = 'failed' THEN 'error' ELSE outcome END AS outcome, count(*) AS n,
               round(count(*)::numeric / sum(count(*)) OVER (), 4) AS share
        FROM turns WHERE outcome <> 'aborted' GROUP BY 1 ORDER BY 1""", False),
    "outcome_share": ("""
        SELECT outcome, count(*) AS n, round(count(*)::numeric / sum(count(*)) OVER (), 4) AS share
        FROM turns GROUP BY outcome ORDER BY outcome""", False),  # all six stored outcomes (diagnosis)
    "thumbs_up_ratio": ("""
        SELECT {d}count(*) FILTER (WHERE value = 'up') AS up, count(*) FILTER (WHERE value = 'down') AS down,
               round(count(*) FILTER (WHERE value = 'up')::numeric / nullif(count(*), 0), 4) AS ratio
        FROM last_feedback {g}""", True),
    "latency": (f"""
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95
        FROM turns WHERE {_FINISHED} AND latency_ms IS NOT NULL""", False),
    # -- answer quality tab (FEAT-045); the list of thumbs-down answers is down_answers()
    "refusal_reasons": ("""
        SELECT reason_code, count(*) AS n FROM turns WHERE outcome = 'refused'
        GROUP BY reason_code ORDER BY n DESC, reason_code""", False),
    "down_reasons": ("""
        SELECT choice, count(*) AS n FROM last_feedback WHERE value = 'down' GROUP BY choice ORDER BY n DESC, choice""",
                     False),
    "up_reasons": ("""
        SELECT choice, count(*) AS n FROM last_feedback WHERE value = 'up' GROUP BY choice ORDER BY n DESC, choice""",
                   False),
    "failed_stages": ("""
        SELECT CASE WHEN failed_stage IN ('search', 'stat', 'chart') THEN failed_stage ELSE 'other' END AS failed_stage,
               count(*) AS n FROM turns WHERE failed_stage IS NOT NULL GROUP BY 1 ORDER BY n DESC, 1""", False),
    # T3-50: how the question was read (new / carry_over / reference / chart_only / multi) against the outcome and the
    # last feedback: do rewritten turns fail or get a thumbs-down more often? NULL kind = the turn raised (no result).
    "rewrite_kinds": ("""
        SELECT coalesce(t.rewrite_kind, 'unknown') AS rewrite_kind, count(*) AS n,
               count(*) FILTER (WHERE t.outcome = 'answered') AS answered,
               round(count(*) FILTER (WHERE t.outcome = 'answered')::numeric / count(*), 4) AS answered_share,
               count(*) FILTER (WHERE f.value = 'up') AS up, count(*) FILTER (WHERE f.value = 'down') AS down,
               round(count(*) FILTER (WHERE f.value = 'up')::numeric / nullif(count(f.value), 0), 4) AS up_ratio
        FROM turns t LEFT JOIN last_feedback f USING (request_id)
        GROUP BY 1 ORDER BY n DESC, 1""", False),
    # -- usage tab (FEAT-046)
    "top_tables": (f"""
        SELECT picked_key, max(survey_name) AS survey_name, count(*) AS n FROM turns
        WHERE outcome = 'answered' AND picked_key IS NOT NULL
        GROUP BY picked_key ORDER BY n DESC, picked_key LIMIT {TOP_TABLES}""", False),
    "turns_per_conversation": ("""
        SELECT CASE WHEN turns >= 4 THEN '4+' ELSE turns::text END AS turns, count(*) AS n
        FROM (SELECT conversation_id, count(DISTINCT turn_index) AS turns FROM turns GROUP BY conversation_id) c
        GROUP BY 1 ORDER BY 1""", False),
    # answers with numbers whose source was clicked / answers with numbers
    "citation_click_rate": ("""
        SELECT count(DISTINCT t.request_id) FILTER (WHERE c.request_id IS NOT NULL) AS clicked,
               count(DISTINCT t.request_id) AS with_numbers,
               round(count(DISTINCT t.request_id) FILTER (WHERE c.request_id IS NOT NULL)::numeric
                     / nullif(count(DISTINCT t.request_id), 0), 4) AS rate
        FROM turns t LEFT JOIN ui_events c ON c.request_id = t.request_id AND c.event_type = 'citation_click'
        WHERE t.has_numbers""", False),
    # T3-68: answers copied at least once / answered questions. Not has_numbers like the citation rate: a sentence-only
    # or chart answer can be copied too. Several copies of one answer count once.
    "copy_rate": ("""
        SELECT count(DISTINCT t.request_id) FILTER (WHERE c.request_id IS NOT NULL) AS copied,
               count(DISTINCT t.request_id) AS answered,
               round(count(DISTINCT t.request_id) FILTER (WHERE c.request_id IS NOT NULL)::numeric
                     / nullif(count(DISTINCT t.request_id), 0), 4) AS rate
        FROM turns t LEFT JOIN ui_events c ON c.request_id = t.request_id AND c.event_type = 'copy_answer'
        WHERE t.outcome = 'answered'""", False),
    # T3-68: questions the user sent again with 다시 시도 (retry_of) / questions, split by how the retried turn ended. The
    # button also regenerates a finished answer; the retried row tells the two apart. No row for the retried turn (its
    # log write failed, or another day's filter): unknown_origin, not a guess. The front server's own reconnect after an
    # error (retry_kind 'auto') is counted apart and is not in the rate; NULL kind (older clients) is counted as the user.
    "retry_rate": (f"""
        SELECT count(*) FILTER (WHERE {_USER_RETRY} AND o.outcome IN {_FAILED_OUTCOMES}) AS after_failure,
               count(*) FILTER (WHERE {_USER_RETRY} AND o.outcome NOT IN {_FAILED_OUTCOMES}) AS regenerate,
               count(*) FILTER (WHERE {_USER_RETRY} AND o.request_id IS NULL) AS unknown_origin,
               count(*) FILTER (WHERE t.retry_kind = 'auto') AS auto_reconnect,
               count(*) AS questions,
               round(count(*) FILTER (WHERE {_USER_RETRY} AND o.outcome IN {_FAILED_OUTCOMES})::numeric
                     / nullif(count(*), 0), 4) AS after_failure_rate,
               round(count(*) FILTER (WHERE {_USER_RETRY})::numeric / nullif(count(*), 0), 4) AS rate
        FROM turns t LEFT JOIN request_logs o ON o.request_id = t.retry_of""", False),
    "abort_rate": ("""
        SELECT {d}count(*) FILTER (WHERE outcome = 'aborted') AS aborted, count(*) AS questions,
               round(count(*) FILTER (WHERE outcome = 'aborted')::numeric / nullif(count(*), 0), 4) AS rate
        FROM turns {g}""", True),
    # -- performance and cost tab (FEAT-047; steps and tokens per model are Prometheus)
    "llm_usage": ("""
        SELECT round(avg(llm_calls), 2) AS calls, round(avg(input_tokens), 2) AS input_tokens,
               round(avg(output_tokens), 2) AS output_tokens
        FROM turns""", False),
    # T3-68 log quality: screen events that failed the intake checks, by reason. Counts, not a rate (the number of
    # events received is not stored). ingest_rejects has no member or internal column: only the date range applies.
    # Server write failures live in the backend process (GET /ops), not here.
    "log_quality": ("""
        SELECT reason, coalesce(event_type, '') AS event_type, sum(n) AS n FROM ingest_rejects
        WHERE received_at >= :start AND received_at < :end
        GROUP BY reason, 2 ORDER BY n DESC, reason, 2""", False),
    "first_token": (f"""
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY first_token_ms) AS p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY first_token_ms) AS p95
        FROM turns WHERE {_FINISHED} AND first_token_ms IS NOT NULL""", False),  # not on a tab (close to latency today)
    # -- cleaning and failure types (T3-122, KOS-167). Rows are never deleted: `clean` leaves out what would count one
    # question twice, and the failure types, stages and latency read `clean`. Bodies start with ", " to add CTEs.
    "clean_counts": (f""", {_CLEAN} SELECT
        (SELECT count(*) FROM turns) AS turns,
        (SELECT count(*) FROM dup WHERE reason = 'user_retry') AS user_retry_dup,
        (SELECT count(*) FROM dup WHERE reason = 'auto_retry') AS auto_retry_dup,
        (SELECT count(*) FROM dup WHERE reason = 'double_submit') AS double_submit,
        (SELECT count(*) FROM clean) AS kept""", False),
    "failure_types": (f""", {_CLEAN}, {_FAILURE_LABELS}
        SELECT kind AS failure_type, count(DISTINCT request_id) AS n,
               round(count(DISTINCT request_id)::numeric / nullif((SELECT count(*) FROM clean), 0), 4) AS share
        FROM labels GROUP BY kind ORDER BY n DESC, kind""", False),
    "failure_by_stage": (f""", {_CLEAN}
        SELECT coalesce(failed_stage, 'none') AS stage, count(*) AS n,
               round(count(*)::numeric / nullif((SELECT count(*) FROM clean), 0), 4) AS share
        FROM clean WHERE outcome IN ('error', 'failed') GROUP BY 1 ORDER BY n DESC, 1""", False),
    "latency_buckets": (f""", {_CLEAN}
        SELECT CASE WHEN latency_ms < 5000 THEN '0-5s' WHEN latency_ms < 10000 THEN '5-10s'
                    WHEN latency_ms < 20000 THEN '10-20s' WHEN latency_ms <= {SLOW_MS} THEN '20-30s'
                    WHEN latency_ms < 60000 THEN '30-60s' ELSE '60s+' END AS bucket,
               min(latency_ms) AS lo, count(*) AS n
        FROM clean WHERE {_FINISHED} AND latency_ms IS NOT NULL GROUP BY 1 ORDER BY lo""", False),
    "latency_tail": (f""", {_CLEAN}
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) AS p50,
               percentile_cont(0.9) WITHIN GROUP (ORDER BY latency_ms) AS p90,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95,
               percentile_cont(0.99) WITHIN GROUP (ORDER BY latency_ms) AS p99,
               count(*) FILTER (WHERE latency_ms > {SLOW_MS}) AS slow
        FROM clean WHERE {_FINISHED} AND latency_ms IS NOT NULL""", False),
}
TABS = {
    "summary": ("question_count", "outcome_ratio", "thumbs_up_ratio", "latency"),
    "quality": ("refusal_reasons", "down_reasons", "up_reasons", "failed_stages", "rewrite_kinds"),  # + down_answers()
    "usage": ("top_tables", "turns_per_conversation", "citation_click_rate", "abort_rate", "copy_rate", "retry_rate"),
    "cost": ("llm_usage", "log_quality"),
}

_DOWN_ANSWERS = """
    SELECT created_at, question, rewrite_kind,
           (SELECT string_agg(w.text, ' / ' ORDER BY w.seq) FROM request_rewrites w
            WHERE w.request_id = last_feedback.request_id) AS rewritten,
           picked_key, survey_name, outcome, choice, feedback_reason AS reason, request_id,
           count(*) OVER () AS total
    FROM last_feedback WHERE value = 'down'
    ORDER BY created_at DESC, request_id LIMIT :limit OFFSET :offset"""


def _sql(body: str) -> str:
    return f"WITH {_TURNS}, {_LAST_FEEDBACK} {body}"


def query(session: Session, name: str, flt: MetricFilter, *, by_day: bool = False) -> list[dict]:
    """Rows of one metric under the filter; with by_day (question_count, thumbs_up_ratio, abort_rate) one row per KST
    day, first column `day`. Side effects: reads the database."""
    body, daily = METRICS[name]
    if by_day and not daily:
        raise ValueError(f"{name} has no daily series")
    body = body.replace("{d}", f"{_DAY} AS day, " if by_day else "")
    body = body.replace("{g}", "GROUP BY day ORDER BY day" if by_day else "")
    return [dict(row) for row in session.execute(text(_sql(body)), flt.params()).mappings()]


def down_answers(session: Session, flt: MetricFilter, *, page: int = 1, size: int = 20) -> dict:
    """The thumbs-down answers, newest first: date, masked question (empty after the retention period), how it was read
    and the masked rewritten question(s) joined by " / " (T3-50; empty when not rewritten or after retention), table,
    survey, outcome, choice code, masked reason, request_id (Jaeger). Returns {"total", "rows"}. Side effects: reads."""
    if page < 1 or not 1 <= size <= 100:
        raise ValueError("page starts at 1 and size is 1..100")
    rows = [dict(r) for r in session.execute(text(_sql(_DOWN_ANSWERS)),
                                              {**flt.params(), "limit": size, "offset": (page - 1) * size}).mappings()]
    total = rows[0]["total"] if rows else 0
    for r in rows:
        del r["total"]
    return {"total": total, "rows": rows}


# ---------------------------------------------------------------- data review (T3-52)
# Review lists read request_logs directly (no `turns` CTE), so the outcome / session condition reaches the table scan and
# the composite indexes of migration 0006 serve it: (outcome, created_at) for one outcome over a period, (session_id,
# created_at) for one user's questions over a period. Each row gets its feedback with one lookup on the unique
# feedback.request_id index (one row per answer, T3-55), so only the feedback of the listed questions is read.
_REVIEW_FILTER = """created_at >= :start AND created_at < :end
      AND (:include_internal OR NOT is_internal)
      AND (:user = 'all' OR is_member = (:user = 'member'))"""
_REVIEW_COLUMNS = """t.request_id, t.created_at, t.conversation_id, t.turn_index, t.session_id, t.is_member, t.outcome,
           t.reason_code, t.failed_stage, t.picked_key, t.survey_name, t.question, t.rewrite_kind,
           f.value AS feedback, f.category AS feedback_choice"""
# a lateral subquery, so only value and category come in (feedback.created_at / session_id would make the unaliased
# WHERE of _REVIEW_FILTER ambiguous)
_REVIEW_FEEDBACK = """LEFT JOIN LATERAL (
        SELECT fb.value, fb.category FROM feedback fb WHERE fb.request_id = t.request_id) f ON true"""


def _review_where(outcome: str | None, session_id) -> tuple[str, dict]:
    """The review WHERE clause and its extra parameters. A condition is written only when it is given (an "x IS NULL
    OR" form would keep the planner from the composite index). ValueError for an unknown outcome."""
    from kosis_store.log_models import OUTCOMES

    where, extra = [_REVIEW_FILTER], {}
    if outcome is not None:
        if outcome not in OUTCOMES:
            raise ValueError(f"outcome must be one of {', '.join(OUTCOMES)}, not {outcome!r}")
        where.append("outcome = :outcome")
        extra["outcome"] = outcome
    if session_id is not None:
        where.append("session_id = :session_id")
        extra["session_id"] = session_id
    return "\n      AND ".join(where), extra


def review_turns(session: Session, flt: MetricFilter, *, outcome: str | None = None, session_id=None, page: int = 1,
                 size: int = 50) -> list[dict]:
    """Questions to review under the common filter, with their last feedback (T3-52).

    outcome: one stored outcome (answered, refused, clarify, failed, error, aborted), newest first. session_id: one
    user's questions in time order (oldest first), to follow the flow. Neither: all questions of the period, newest
    first. The text columns are the masked values (empty after retention). Count with review_count. Side effects: reads.
    """
    sql, params = review_sql(flt, outcome=outcome, session_id=session_id, page=page, size=size)
    return [dict(r) for r in session.execute(text(sql), params).mappings()]


def review_sql(flt: MetricFilter, *, outcome: str | None = None, session_id=None, page: int = 1,
               size: int = 50) -> tuple[str, dict]:
    """The SQL and parameters review_turns runs (also for EXPLAIN in tests and checks). Side effects: none."""
    if page < 1 or not 1 <= size <= 500:
        raise ValueError("page starts at 1 and size is 1..500")
    where, extra = _review_where(outcome, session_id)
    order = "ASC" if session_id is not None and outcome is None else "DESC"
    sql = (f"SELECT {_REVIEW_COLUMNS}\n    FROM request_logs t {_REVIEW_FEEDBACK}\n    WHERE {where}\n"
           f"    ORDER BY t.created_at {order}, t.request_id LIMIT :limit OFFSET :offset")
    return sql, {**flt.params(), **extra, "limit": size, "offset": (page - 1) * size}


def review_count(session: Session, flt: MetricFilter, *, outcome: str | None = None, session_id=None) -> int:
    """How many questions review_turns would list over all pages (counted apart, so a page stops early). Side
    effects: reads."""
    where, extra = _review_where(outcome, session_id)
    return session.execute(text(f"SELECT count(*) FROM request_logs WHERE {where}"), {**flt.params(), **extra}).scalar()


def tab(session: Session, name: str, flt: MetricFilter) -> dict[str, list[dict]]:
    """All metrics of a screen tab (summary, quality, usage, cost) under one filter. Side effects: reads."""
    return {m: query(session, m, flt) for m in TABS[name]}


def day_range(day: date) -> dict[str, datetime]:
    """The timezone-aware bounds [start, end) of a KST date. Side effects: none."""
    start = datetime.combine(day, time(0), tzinfo=KST)
    return {"start": start, "end": start + timedelta(days=1)}


def metric(session: Session, name: str, day: date) -> list[dict]:
    """One metric for one KST date, all users, internal traffic left out (T3-36 shape). Side effects: reads."""
    return query(session, name, MetricFilter(day, day))


# Retention: the text goes, the row stays. Returns the rows it changed.
# T3-99: the answer the user saw goes with the question (answer_detail stays: allowed keys only, no free text)
PURGE_QUESTIONS = ("UPDATE request_logs SET question = NULL, answer_text = NULL"
                   " WHERE (question IS NOT NULL OR answer_text IS NOT NULL) AND created_at < :before")
# T3-48: the feedback reason of a screen event is the other free text column
PURGE_FEEDBACK_REASONS = "UPDATE ui_events SET reason = NULL WHERE reason IS NOT NULL AND received_at < :before"
# T3-50: the rewritten question carries the question's words, so it goes with the same retention
PURGE_REWRITES = "UPDATE request_rewrites SET text = NULL WHERE text IS NOT NULL AND created_at < :before"
# T3-72: a step's reasoning can quote the question, so it goes with the same retention (the detail keys stay)
PURGE_SPAN_TEXTS = "UPDATE request_spans SET text = NULL WHERE text IS NOT NULL AND created_at < :before"


# ---------------------------------------------------------------- analysis of how questions were read (T3-98)
# How the agent cut and rewrote questions, and how each step went, over the common filter. Reads request_spans.detail
# (allowed keys only, T3-72 + T3-98) joined to `turns`: no question text, no statistic. Harness turns follow the filter.
# T3-102: the split moved from classify_question to plan_tables; older rows keep it on classify_question
_CLASSIFY = "s.name IN ('execute_tool classify_question', 'execute_tool plan_tables')"
_QUERIES = "s.name = 'execute_tool rewrite_queries'"
_INPUT_STEPS = ("'execute_tool retrieve_candidates'", "'execute_tool search_tables'", "'execute_tool summarize_stat'")
ANALYSIS = {
    # 1. how the question was read (request_logs.rewrite_kind) and how those turns ended
    "read_kinds": """
        SELECT coalesce(t.rewrite_kind, 'unknown') AS rewrite_kind, count(*) AS n,
               count(*) FILTER (WHERE t.outcome = 'answered') AS answered,
               count(*) FILTER (WHERE t.outcome = 'refused') AS refused,
               count(*) FILTER (WHERE t.outcome = 'clarify') AS clarify,
               count(*) FILTER (WHERE t.outcome IN ('failed', 'error')) AS failed
        FROM turns t GROUP BY 1 ORDER BY n DESC, 1""",
    # 2. how many sub-questions the split made (from the classify step, so same-table splits count too)
    "sub_question_counts": f"""
        SELECT (s.detail->>'n_sub_questions')::int AS n_sub_questions, count(*) AS n,
               count(*) FILTER (WHERE t.rewrite_kind = 'multi') AS run_per_sub_question,
               count(*) FILTER (WHERE t.rewrite_kind IS DISTINCT FROM 'multi') AS merged_same_table,
               count(*) FILTER (WHERE t.outcome = 'answered') AS answered
        FROM turns t JOIN request_spans s USING (request_id)
        WHERE {_CLASSIFY} AND (s.detail->>'n_sub_questions')::int > 1
        GROUP BY 1 ORDER BY 1""",
    # 3. who split it (rule | llm) and the outcome
    "split_by": f"""
        SELECT s.detail->>'split_by' AS split_by, count(*) AS n,
               count(*) FILTER (WHERE t.outcome = 'answered') AS answered,
               count(*) FILTER (WHERE t.outcome <> 'answered') AS not_answered
        FROM turns t JOIN request_spans s USING (request_id)
        WHERE {_CLASSIFY} AND s.detail->>'split_by' IS NOT NULL
        GROUP BY 1 ORDER BY n DESC, 1""",
    # 4. the search / calc sentences of #93: written, dropped by the code check, and (T3-113) flagged but used
    "query_rewrites": f"""
        SELECT count(*) AS turns,
               count(*) FILTER (WHERE (s.detail->>'search_written')::boolean) AS search_written,
               count(*) FILTER (WHERE (s.detail->>'calc_written')::boolean) AS calc_written,
               count(*) FILTER (WHERE s.detail->>'search_dropped' IS NOT NULL) AS search_dropped,
               count(*) FILTER (WHERE s.detail->>'calc_dropped' IS NOT NULL) AS calc_dropped,
               count(*) FILTER (WHERE s.detail->>'search_flagged' IS NOT NULL) AS search_flagged,
               count(*) FILTER (WHERE s.detail->>'by' = 'none') AS no_llm
        FROM turns t JOIN request_spans s USING (request_id) WHERE {_QUERIES}""",
    "query_drop_reasons": f"""
        SELECT x.stage, x.reason, count(*) AS n
        FROM turns t JOIN request_spans s USING (request_id),
             LATERAL (VALUES ('search', s.detail->>'search_dropped'), ('calc', s.detail->>'calc_dropped'),
                             ('parts', s.detail->>'parts_dropped'),
                             ('search_flagged', s.detail->>'search_flagged'),
                             ('parts_flagged', s.detail->>'parts_flagged')) AS x(stage, reason)
        WHERE {_QUERIES} AND x.reason IS NOT NULL
        GROUP BY 1, 2 ORDER BY n DESC, 1, 2""",
    # 5. turns whose steps ran on another sentence than the question (sub-question or rewrite) and how they ended
    "rewritten_input_outcomes": f"""
        , used AS (
            SELECT t.request_id, t.outcome,
                   bool_or((s.detail->>'input_differs')::boolean) AS input_differs
            FROM turns t JOIN request_spans s USING (request_id)
            WHERE s.name IN ({", ".join(_INPUT_STEPS)})
            GROUP BY 1, 2)
        SELECT coalesce(input_differs, false) AS input_differs, count(*) AS n,
               count(*) FILTER (WHERE outcome = 'answered') AS answered,
               round(count(*) FILTER (WHERE outcome = 'answered')::numeric / count(*), 4) AS answered_share
        FROM used GROUP BY 1 ORDER BY 1""",
    # 6. each step: how often, how often it failed, how long
    "step_health": """
        SELECT s.kind, s.name, count(*) AS n,
               count(*) FILTER (WHERE s.status = 'error') AS errors,
               round(count(*) FILTER (WHERE s.status = 'error')::numeric / count(*), 4) AS error_rate,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY s.duration_ms) AS p50_ms,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY s.duration_ms) AS p95_ms
        FROM turns t JOIN request_spans s USING (request_id)
        WHERE s.kind IN ('tool', 'llm', 'node')
        GROUP BY 1, 2 ORDER BY n DESC, 2""",
}


def analysis(session: Session, flt: MetricFilter) -> dict[str, list[dict]]:
    """Every ANALYSIS query under the filter, by name. Side effects: reads the database."""
    return {name: [dict(r) for r in session.execute(text(f"WITH {_TURNS} {body}"), flt.params()).mappings()]
            for name, body in ANALYSIS.items()}


_STEP_ROWS = """
    SELECT seq, parent_seq, name, kind, stage, start_ms, duration_ms, status, error_type, model,
           input_tokens, output_tokens, detail, text
    FROM request_spans WHERE request_id = :rid ORDER BY seq"""
_TURN_ROW = """
    SELECT request_id, created_at, question, outcome, reason_code, failed_stage, rewrite_kind, interpreted_by,
           picked_key, latency_ms, llm_calls, is_internal
    FROM request_logs WHERE request_id = :rid"""
_REWRITES = "SELECT seq, kind, text FROM request_rewrites WHERE request_id = :rid ORDER BY seq"


def _lines(text_value: str | None, prefix: str) -> list[str]:
    return [line[len(prefix):].strip() for line in (text_value or "").splitlines() if line.startswith(prefix)]


def _split_output(step: dict) -> dict:
    """T3-97: a step's stored text as `reasoning` (the reasoning lines) and `output` (the step's masked result JSON,
    parsed; {"omitted": true, "length": n} when it was too long). `text` stays as stored."""
    reasoning, output = [], None
    for line in (step.get("text") or "").splitlines():
        if line.startswith("@@output@@ "):  # the last line (kosis_store.log_rows.OUTPUT_LINE)
            try:
                output = json.loads(line[len("@@output@@ "):])
            except ValueError:
                output = None
        else:
            reasoning.append(line)
    step["reasoning"] = "\n".join(reasoning) or None
    step["output"] = output
    return step


def turn_steps(session: Session, request_id: str) -> dict | None:
    """One turn as an analysis record (T3-98): the question row, its rewrites, every step (span) in order, and a summary
    of how it was cut and rewritten. None when there is no such turn. Texts are the stored masked ones (NULL after the
    retention period). `query_rewrite_used` is inferred: a step ran on another sentence than the question while the
    rewrite step wrote one (AGENT_REWRITE itself is not logged). Side effects: reads the database."""
    turn = session.execute(text(_TURN_ROW), {"rid": request_id}).mappings().first()
    if turn is None:
        return None
    steps = [_split_output(dict(r)) for r in session.execute(text(_STEP_ROWS), {"rid": request_id}).mappings()]
    rewrites = [dict(r) for r in session.execute(text(_REWRITES), {"rid": request_id}).mappings()]
    tool = lambda name: [s for s in steps if s["name"] == f"execute_tool {name}"]  # noqa: E731
    classify = (tool("plan_tables") or tool("classify_question") or [{}])[0]  # T3-102: the split is on plan_tables
    queries = (tool("rewrite_queries") or [{}])[0]
    cdetail, qdetail = classify.get("detail") or {}, queries.get("detail") or {}
    searches = [{"input_question": (_lines(s.get("text"), "input_question:") or [None])[0],
                 "picked": ((s.get("detail") or {}).get("picked") or [None])[0],
                 "route": (s.get("detail") or {}).get("route")} for s in tool("search_tables")]
    differs = any((s.get("detail") or {}).get("input_differs") for s in steps)
    summary = {
        "rewrite_kind": turn["rewrite_kind"], "split_by": cdetail.get("split_by"),
        "n_sub_questions": cdetail.get("n_sub_questions"),
        "sub_questions": [line.split(":", 1)[1].strip() for line in (classify.get("text") or "").splitlines()
                          if line.startswith("sub_question ") and ":" in line],
        "searches": searches,
        "search_query": (_lines(queries.get("text"), "search_query:") or [None])[0],
        "calc_query": (_lines(queries.get("text"), "calc_query:") or [None])[0],
        "query_dropped": {k: qdetail.get(f"{k}_dropped") for k in ("search", "calc", "parts") if qdetail.get(f"{k}_dropped")},
        "query_flagged": {k: qdetail.get(f"{k}_flagged") for k in ("search", "parts") if qdetail.get(f"{k}_flagged")},
        "query_rewrite_used": bool(differs and (qdetail.get("search_written") or qdetail.get("calc_written"))),
        "failed_steps": [s["name"] for s in steps if s["status"] == "error"],
    }
    return {"turn": dict(turn), "rewrites": rewrites, "summary": summary, "steps": steps}


def purge_questions(session: Session, before: datetime) -> int:
    """Set the question and answer text of rows older than `before` to NULL; returns how many. Side effects: updates
    rows."""
    return session.execute(text(PURGE_QUESTIONS), {"before": before}).rowcount


def purge_feedback_reasons(session: Session, before: datetime) -> int:
    """Set the feedback reason of screen events received before `before` to NULL; returns how many (T3-48).
    Side effects: updates rows."""
    return session.execute(text(PURGE_FEEDBACK_REASONS), {"before": before}).rowcount


def purge_rewrites(session: Session, before: datetime) -> int:
    """Set the text of rewritten questions stored before `before` to NULL; returns how many (T3-50). Run it with
    purge_questions and the same cutoff. Side effects: updates rows."""
    return session.execute(text(PURGE_REWRITES), {"before": before}).rowcount


def purge_span_texts(session: Session, before: datetime) -> int:
    """Set the reasoning text of turn spans stored before `before` to NULL; returns how many (T3-72). Run it with
    purge_questions and the same cutoff. Side effects: updates rows."""
    return session.execute(text(PURGE_SPAN_TEXTS), {"before": before}).rowcount


def purge_texts(session: Session, before: datetime) -> dict[str, int]:
    """All free text past retention: questions, rewritten questions, span reasoning, feedback reasons. Returns the rows
    changed per column. Side effects: updates rows."""
    return {"question": purge_questions(session, before), "rewrite": purge_rewrites(session, before),
            "span_text": purge_span_texts(session, before), "feedback_reason": purge_feedback_reasons(session, before)}


# ---------------------------------------------------------------- personal data re-check (T3-122, KOS-167)
# The free-text columns are masked before they are stored (kosis_store.masking). This counts what got through: the
# same four shapes, written as PostgreSQL regular expressions (tests hold them to masking._PATTERNS), plus a wider
# long-digit shape that may be a bank account (it also catches table codes, so a person reads those rows).
PII_SQL = {
    "email": r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    "rrn": r"(^|[^0-9])[0-9]{6}[[:space:]]?-[[:space:]]?[1-8][0-9]{6}($|[^0-9])",
    "card": r"(^|[^0-9])[0-9]{4}[ -]?[0-9]{4}[ -]?[0-9]{4}[ -]?[0-9]{4}($|[^0-9])",
    "phone": r"(^|[^0-9])(01[016789]|0[2-6][0-9]?)[-. ]?[0-9]{3,4}[-. ]?[0-9]{4}($|[^0-9])",
}
PII_WIDE_SQL = {"long_digits": r"(^|[^0-9,.])[0-9]{10,14}($|[^0-9,.])"}
PII_COLUMNS = (  # (table, text column, time column): every free-text column the log keeps
    ("request_logs", "question", "created_at"),
    ("request_logs", "answer_text", "created_at"),
    ("request_rewrites", "text", "created_at"),
    ("request_spans", "text", "created_at"),
    ("feedback", "reason", "created_at"),
    ("ui_events", "reason", "received_at"),
)


def pii_recheck_sql(*, wide: bool = False) -> str:
    """One SELECT that counts, per column and pattern, the rows in [:start, :end) whose text matches. Side effects:
    none."""
    patterns = {**PII_SQL, **(PII_WIDE_SQL if wide else {})}
    parts = []
    for table, column, at in PII_COLUMNS:
        for name, rx in patterns.items():
            quoted = rx.replace("'", "''")
            parts.append(f"SELECT '{table}.{column}' AS col, '{name}' AS pattern, count(*) AS n FROM {table} "
                         f"WHERE {column} ~ '{quoted}' AND {at} >= :start AND {at} < :end")
    return "\nUNION ALL\n".join(parts) + "\nORDER BY col, pattern"


def pii_recheck(session: Session, flt: MetricFilter, *, wide: bool = False) -> list[dict]:
    """Rows of pii_recheck_sql under the filter's dates (all users and internal rows: text is text). Side effects:
    reads."""
    params = flt.params()
    return [dict(r) for r in session.execute(text(pii_recheck_sql(wide=wide)),
                                             {"start": params["start"], "end": params["end"]}).mappings()]
