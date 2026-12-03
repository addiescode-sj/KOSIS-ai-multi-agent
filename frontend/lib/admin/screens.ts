import { z } from "zod";

// Runtime shapes of the operator app's screen API (admin/app/main.py, T3-67): who is signed in, the home cards, the
// question list and one question, the thumbs-down inbox and a saved review. Only what the screens draw is listed;
// extra fields pass through (looseObject), a missing one fails the check. Times are ISO strings (UTC).

const Time = z.string();
const Code = z.string().nullable(); // a stored code (outcome, reason, stage, choice); shown through the labels
const Num = z.number();

export const Labels = z.record(z.string(), z.record(z.string(), z.string())); // kind → code → Korean name

export const Me = z.looseObject({
  user_id: z.string(),
  name: z.string().nullable(),
  form_token: z.string(), // sent back as X-Admin-Token on a save
  grafana: z.string().nullable(),
  labels: Labels,
  statuses: z.array(z.string()),
  outcomes: z.array(z.string()),
});
export type Me = z.infer<typeof Me>;

// One question as the list shows it (log_metrics review_turns)
export const QuestionRow = z.looseObject({
  request_id: z.string(),
  created_at: Time,
  question: z.string().nullable(), // masked; null after retention or for team/eval traffic
  outcome: z.string(),
  reason_code: Code,
  failed_stage: Code,
  picked_key: Code,
  survey_name: Code,
  feedback: z.enum(["up", "down"]).nullable(),
});
export type QuestionRow = z.infer<typeof QuestionRow>;

// One thumbs-down answer with its review state (admin/app/queries.feedback_inbox)
export const InboxRow = z.looseObject({
  request_id: z.string(),
  received_at: Time,
  question: z.string().nullable(),
  outcome: z.string(),
  survey_name: Code,
  choice: Code,
  feedback_reason: z.string().nullable(),
  status: z.string(),
  assignee_id: z.string().nullable(),
  assignee: z.string().nullable(),
  note: z.string().nullable(),
  issue_key: z.string().nullable(),
  review_updated_at: Time.nullable(),
});
export type InboxRow = z.infer<typeof InboxRow>;

export const Home = z.looseObject({
  db_ok: z.boolean(),
  questions: Num,
  errors: Num,
  aborted: Num,
  p95: Num.nullable(),
  new_down: Num,
  problems: z.array(z.looseObject({ request_id: z.string(), created_at: Time, outcome: z.string(), failed_stage: Code })),
  inbox: z.array(z.looseObject({ request_id: z.string(), received_at: Time, choice: Code })),
  read_at: Time,
});
export type Home = z.infer<typeof Home>;

const Page = { notice: z.string().nullable(), page_no: Num, page_size: Num, total: Num };

export const QuestionList = z.looseObject({
  filter: z.looseObject({ start: z.string(), end: z.string(), user: z.string(), internal: z.boolean(), outcome: z.string().nullable() }),
  ...Page,
  rows: z.array(QuestionRow),
});
export type QuestionList = z.infer<typeof QuestionList>;

export const Person = z.looseObject({ id: z.string(), name: z.string().nullable() });
export type Person = z.infer<typeof Person>;

export const Review = z.looseObject({
  status: z.string(),
  assignee_id: z.string().nullable(),
  assignee: z.string().nullable(),
  note: z.string().nullable(),
  issue_key: z.string().nullable(),
  updated_at: Time, // sent back as `seen`: the save is refused when someone saved after it
  updated_by: z.string().nullable(),
});
export type Review = z.infer<typeof Review>;

// T3-99: what the turn answered (kosis_store.log_rows.answer_from_turn). Allowed keys only; absent on rows before T3-99.
export const AnswerFact = z.looseObject({
  id: z.string().optional(),
  value: Num.nullable().optional(),
  unit: z.string().nullable().optional(),
  period: z.string().nullable().optional(),
  dims: z.record(z.string(), z.string()).nullable().optional(),
  derivation: z.string().nullable().optional(),
});
export type AnswerFact = z.infer<typeof AnswerFact>;
export const AnswerDetail = z.looseObject({
  origin: z.string().optional(),
  table_key: z.string().optional(),
  source: z.looseObject({ survey_nm: z.string().optional(), tbl_nm: z.string().optional() }).optional(),
  facts: z.array(AnswerFact).optional(),
  numbers_verified: z.boolean().optional(),
  defaults: z.record(z.string(), z.string()).optional(),
  chart: z.looseObject({
    kind: z.string().nullable().optional(),
    unit: z.string().nullable().optional(),
    series: z.array(z.looseObject({ name: z.string().nullable().optional(), points: Num, periods: z.array(z.string().nullable()) })),
  }).optional(),
  review: z.record(z.string(), z.boolean().nullable()).optional(),
  subs: z.array(z.looseObject({ table_key: z.string().nullable().optional(), outcome: z.string().nullable().optional(), reason: z.string().nullable().optional(), facts: z.array(AnswerFact).optional() })).optional(),
});
export type AnswerDetail = z.infer<typeof AnswerDetail>;

export const QuestionDetail = z.looseObject({
  row: z.looseObject({
    request_id: z.string(),
    created_at: Time,
    question: z.string().nullable(),
    is_internal: z.boolean(),
    is_member: z.boolean(),
    rewrite_kind: Code,
    interpreted_by: Code,
    outcome: z.string(),
    reason_code: Code,
    failed_stage: Code,
    survey_name: Code,
    picked_key: Code,
    has_numbers: z.boolean(),
    has_chart: z.boolean(),
    latency_ms: Num.nullable(),
    first_token_ms: Num.nullable(),
    llm_calls: Num,
    input_tokens: Num,
    output_tokens: Num,
    answer_text: z.string().nullish(),
    answer_detail: AnswerDetail.nullish(),
  }),
  rewrites: z.array(z.looseObject({ seq: Num, kind: z.string(), text: z.string().nullable() })),
  feedback: z.looseObject({ value: z.enum(["up", "down"]), category: Code, reason: z.string().nullable(), updated_at: Time }).nullable(),
  review: Review.nullable(),
  conversation: z.array(z.looseObject({ request_id: z.string(), turn_index: Num, question: z.string().nullable(), outcome: z.string() })),
  people: z.array(Person),
});
export type QuestionDetail = z.infer<typeof QuestionDetail>;

// GET /admin/api/questions/{id}/steps (T3-98): how one question was cut, rewritten and answered, step by step. Texts are
// the stored masked ones (null after the retention period or for team / eval traffic).
export const Step = z.looseObject({
  seq: Num,
  parent_seq: Num.nullable(),
  name: z.string(),
  kind: z.string(),
  stage: Code,
  start_ms: Num.nullable(),
  duration_ms: Num.nullable(),
  status: z.string(),
  error_type: Code,
  model: Code,
  input_tokens: Num.nullable(),
  output_tokens: Num.nullable(),
  detail: z.record(z.string(), z.unknown()).nullable(),
  text: z.string().nullable(),
  reasoning: z.string().nullable().optional(), // T3-97: the reasoning lines of text
  output: z.unknown().optional(), // T3-97: the step's masked output (decision steps only)
});
export type Step = z.infer<typeof Step>;

export const TurnSteps = z.looseObject({
  summary: z.looseObject({
    rewrite_kind: Code,
    split_by: Code,
    n_sub_questions: Num.nullable(),
    sub_questions: z.array(z.string()),
    searches: z.array(z.looseObject({ input_question: z.string().nullable(), picked: Code, route: Code })),
    search_query: z.string().nullable(),
    calc_query: z.string().nullable(),
    query_dropped: z.record(z.string(), z.string()),
    query_rewrite_used: z.boolean(),
    failed_steps: z.array(z.string()),
  }),
  steps: z.array(Step),
});
export type TurnSteps = z.infer<typeof TurnSteps>;

// GET /admin/api/analysis/rewrites (T3-98): how the agent read questions over a period. The numbers are the operator
// app's (kosis_store.log_metrics.ANALYSIS); the screen only shows them. Numeric columns may come as strings
// (PostgreSQL numeric), so they are read as numbers here.
const N = z.coerce.number();
const NN = z.coerce.number().nullable();
export const LogAnalysis = z.looseObject({
  filter: z.looseObject({ start: z.string(), end: z.string(), user: z.string(), internal: z.boolean() }),
  notice: z.string().nullable(),
  analysis: z.looseObject({
    read_kinds: z.array(z.looseObject({ rewrite_kind: z.string(), n: N, answered: N, refused: N, clarify: N, failed: N })),
    sub_question_counts: z.array(z.looseObject({ n_sub_questions: N, n: N, run_per_sub_question: N, merged_same_table: N, answered: N })),
    split_by: z.array(z.looseObject({ split_by: z.string(), n: N, answered: N, not_answered: N })),
    query_rewrites: z.array(z.looseObject({ turns: N, search_written: N, calc_written: N, search_dropped: N, calc_dropped: N, no_llm: N })),
    query_drop_reasons: z.array(z.looseObject({ stage: z.string(), reason: z.string(), n: N })),
    rewritten_input_outcomes: z.array(z.looseObject({ input_differs: z.boolean(), n: N, answered: N, answered_share: NN })),
    step_health: z.array(z.looseObject({ kind: z.string(), name: z.string(), n: N, errors: N, error_rate: NN, p50_ms: NN, p95_ms: NN })),
  }),
});
export type LogAnalysis = z.infer<typeof LogAnalysis>;

export const Inbox = z.looseObject({
  filter: z.looseObject({ start: z.string(), end: z.string(), status: z.string(), category: z.string().nullable(), assignee: z.string().nullable() }),
  ...Page,
  people: z.array(Person),
  rows: z.array(InboxRow),
});
export type Inbox = z.infer<typeof Inbox>;

// What a save sends (POST /admin/api/feedback/{id})
export const ReviewInput = z.strictObject({
  status: z.string(),
  assignee: z.string(),
  note: z.string().max(200),
  issue_key: z.string(),
  seen: z.string(),
});
export type ReviewInput = z.infer<typeof ReviewInput>;

export const ReviewSaved = z.looseObject({ review: Review });
