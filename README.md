# KOSIS National Statistics AI Agent

**[English](#english) · [한국어](#한국어) · [Wiki](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki) · [Presentation (PDF, KO)](https://raw.githubusercontent.com/wiki/addiescode-sj/KOSIS-ai-multi-agent/assets/project-presentation.pdf)**

![KOSIS AI Agent](https://raw.githubusercontent.com/wiki/addiescode-sj/KOSIS-ai-multi-agent/assets/slides/slide-01.png)

---

## English

> **Ask in plain words, get an answer grounded in official statistics.**

A conversational agent over 2,364 KOSIS (Statistics Korea) population tables. From one natural-language question it finds the right table, has **code** compute the numbers from the source values, and answers with a sentence, a chart, and the source. When there is no evidence, it asks back or explains why instead of making something up.

Team 8 final project, LIKELION AI NLP Bootcamp (6th cohort). Built in three phases: [Phase 1 calculation module](https://github.com/addiescode-sj/KOSIS-ai-nlp-summary) → [Phase 2 retrieval module (RAG)](https://github.com/addiescode-sj/KOSIS-ai-RAG) → **this repo: the integrated agent, service, and operations**. Phases 1 and 2 are git submodules under `vendor/` and are imported as libraries, not rewritten.

### Background and problem

The answers already exist in KOSIS; the hard part is knowing **which table** holds them. Users ask "how many babies were born in Seoul last year", not by table name, and within a single survey there are dozens of near-identical tables (27 in the Vital Statistics "births" group alone) that differ only by region level, category, or period.

In a public statistics service, **a plausible wrong answer is worse than no answer**. We defined three failures to prevent and one product principle:

| Failure | What the user experiences |
|---|---|
| Retrieval error | Gets an answer from the wrong table |
| Numeric hallucination | Gets a number that isn't in the table |
| False refusal | Hears "can't find it" for an answerable question |

> **If there is no evidence for an answer, stop and ask back** — but don't refuse what can be answered.

### How we solved it

| Principle | Solution |
|---|---|
| Users don't know statistical terms or table names | Hybrid retrieval (dense + BM25) → fine-tuned reranker → LLM selector + gate. Embedding and reranker trained with **hard-negative contrastive learning** on near-identical tables |
| Numbers must never be invented | The LLM only **plans** what to compute; **pandas computes** from the source table. Numbers enter the answer only through placeholders and are re-checked |
| Say "I don't know" when you don't | Answerability is judged at several stages, after seeing real candidates; refusals carry a reason; vague questions get a clarifying question |
| Every change must prove itself | Five-layer golden-set evaluation, paired bootstrap adoption rules fixed in advance, OpenTelemetry traces per step |

### Results

| What | Before → after | Measured on |
|---|---|---|
| Retrieval Hit@5 | **50.6% → 94.4%** (Hit@1 86.5%) | 595-question retrieval golden set |
| Embedding · reranker Hit@1 | .349 → .818 · .496 → .761 | Contrastive learning |
| False refusals | **40 → 1** ("no answer" F1 .474 → .882) | 60 answerable questions |
| Unsupported numbers | **0 / 173 turns** | Real-model evaluation |
| Multi-turn conversation success | **.340 → .915** | Multi-turn scenarios |
| Live QA (production build, 12/9) | **49 / 55 turns passed** | [docs/final_eval.md](docs/final_eval.md) |

Numbers come from different sets and conditions and are not merged into one score. See the [wiki](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki) for conditions.

### Architecture

One LangGraph graph with **step-wise decisions and no supervisor**: at each step the LLM picks an action, a conditional edge routes on it, and loop-termination conditions (at most one retry, no repeated search) live in code. Each step is wrapped as a tool so the tool spans can be graded.

```mermaid
flowchart LR
    Q([Question]) --> U{"understand<br/>classify_question"}
    U -->|greeting · clarify · reuse previous table| F
    U -->|vague → merge answer| RW["rewrite<br/>rewrite_question"]
    U -->|search| C
    RW --> C["candidates<br/>retrieve_candidates<br/>dense+BM25 → RRF → rerank1"]
    C --> P{"plan<br/>plan_tables"}
    P -->|single · multi_table| S["search<br/>search_tables<br/>LLM selector + gate"]
    P -->|decompose| M["sub-questions in parallel<br/>(LangGraph Send) → combine_values"]
    S -.no fitting table: rewrite, retry once.-> RW
    S --> ST["statistics<br/>summarize_stat<br/>plan → pandas → check → sentence"]
    ST --> CH["chart<br/>make_chart"] --> RV["review<br/>review_answer"] --> F(["finalize<br/>answered · refused · clarify · failed"])
    M --> CH
```

| Layer | Components |
|---|---|
| Retrieval (Phase 2) | Query rewrite → parse · condition → dense (fine-tuned bge-m3) + BM25 → RRF (50 candidates) → rerank1 (fine-tuned bge-reranker-v2-m3) → rerank2 LLM selector (top 20) → gate |
| Calculation (Phase 1) | judge → plan (rules → LLM fills gaps → LLM full plan) → compute (pandas) → LLM calculation check → key figures → answer sentence → verify numbers → render |
| Agent (this repo) | LangGraph `StateGraph` + PostgreSQL checkpointer, multi-turn carry-over, multi-query planning, separate rewrites for search and calculation |
| Service | FastAPI SSE (step events) · Next.js client · admin screens · PostgreSQL logs joined by `request_id` (= trace id) |
| Infra | AWS EC2: 2 CPU nodes on k3s (frontend, backend, admin, PostgreSQL) + 1 L40S GPU node (vLLM Qwen 27B INT4 and Qwen3-8B, embedder, reranker) · GitHub Actions → GHCR · Grafana · Prometheus · Jaeger |

Per-step map of spans, tools, LLM calls, and prompts: [docs/pipeline-tracing-map.md](docs/pipeline-tracing-map.md) (Korean).

![Agent architecture](https://raw.githubusercontent.com/wiki/addiescode-sj/KOSIS-ai-multi-agent/assets/slides-en/slide-09.png)

### Tech stack

| Area | Technologies |
|---|---|
| LLM · agent | LangGraph, LangChain, Pydantic, vLLM (self-hosted, OpenAI-compatible API), commercial LLM API |
| Retrieval (RAG) | Hybrid search (BM25 + bge-m3 embeddings), cross-encoder reranker, LLM selector, PostgreSQL pgvector |
| Training | PyTorch, Hugging Face, contrastive learning |
| Data · evaluation | pandas, Parquet, layered golden sets with automatic grading, LLM-as-a-judge, RAGAS |
| Observability | OpenTelemetry, Jaeger, Grafana, Alloy, Prometheus |
| Backend | FastAPI (SSE), PostgreSQL (conversations, logs, feedback, LangGraph checkpoints), Alembic |
| Frontend | Next.js, React, TypeScript, TanStack Query, shadcn & Radix, zustand, zod, motion, Recharts, Jest, Playwright |
| Infra · CI | AWS EC2, k3s (2 nodes), Traefik, Docker · Compose, GitHub Actions, GHCR, Kubernetes Secrets |
| Collaboration | Git, GitHub, Linear, Notion, Slack, Claude Code |

### Wiki

[Problem and principles](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Problem-and-Principles) · [Retrieval](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Retrieval) · [Calculation](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Calculation) · [Agent architecture](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Agent-Architecture) · [Reliability and guardrails](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Reliability-and-Guardrails) · [Evaluation and observability](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Evaluation-and-Observability) · [Service and operations](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Service-and-Operations) · [How the team worked](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Team-Process) · [Limitations](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Roadmap)

---

## 한국어

> **말로 물으면, 근거 있는 통계로 답하는 서비스.**

KOSIS 인구 분야 통계표 2,364개를 대상으로 한 대화형 에이전트다. 자연어 질문 하나로 맞는 표를 찾고, 원본 값을 **코드가** 계산해 답 문장 · 차트 · 출처와 함께 돌려준다. 근거가 없으면 지어내지 않고 되묻거나 이유를 말한다.

멋쟁이사자처럼 AI NLP 부트캠프 6기 8팀 최종 프로젝트. [실전 1 계산 모듈](https://github.com/addiescode-sj/KOSIS-ai-nlp-summary) → [실전 2 검색 모듈(RAG)](https://github.com/addiescode-sj/KOSIS-ai-RAG) → **이 저장소: 종합 에이전트 · 서비스 · 운영** 순서로 쌓았다. 실전 1·2는 `vendor/` 아래 submodule로 두고 다시 짜지 않고 import해서 쓴다.

### 배경과 문제 정의

KOSIS에는 답이 이미 있다. 어려운 것은 **어느 표에 있는지** 아는 일이다. 사용자는 표 이름이 아니라 "작년 서울 출생아 수"처럼 말로 묻고, 같은 조사 안에는 지역 단위 · 분류 · 기간만 다른 비슷한 표가 수십 개 있다(인구동향조사 '출생' 묶음만 27개).

공공 통계 서비스에서 **그럴듯한 오답은 답이 없는 것보다 위험하다.** 그래서 막아야 할 실패 세 가지와 제품 원칙 하나를 먼저 정했다.

| 실패 | 사용자가 겪는 일 |
|---|---|
| 검색 오류 | 엉뚱한 통계표로 답을 받음 |
| 수치 환각 | 표에 없는 숫자를 받음 |
| 오거절 | 답할 수 있는 질문인데 "찾을 수 없다"는 말을 들음 |

> **답변 근거가 없으면 멈추고 되묻는다.** 단, 답할 수 있는 건 거절하지 않는다.

### 해결 방법

| 원칙 | 해결 |
|---|---|
| 사용자는 통계 용어와 표 이름을 모른다 | 하이브리드 검색(dense + BM25) → 학습한 리랭커 → LLM 선택기 + gate. 비슷한 표를 **hard negative로 대조학습**해 임베딩 · 리랭커를 학습 |
| 숫자를 지어내면 안 된다 | LLM은 무엇을 계산할지 **계획만**, 숫자는 **pandas가** 원본 표에서 계산. 답 문장의 숫자는 자리표시로만 넣고 다시 대조 |
| 모를 때는 모른다고 한다 | 실제 후보를 본 뒤 여러 단계에서 답변 가능성을 판단, 거절에는 사유, 모호한 질문은 되묻기 |
| 모든 변경은 수치로 증명한다 | 5계층 골든셋 평가, 미리 정한 paired bootstrap 채택 규칙, 단계별 OpenTelemetry 트레이스 |

### 결과

| 무엇을 | 전 → 후 | 기준 |
|---|---|---|
| 검색 Hit@5 | **50.6% → 94.4%** (Hit@1 86.5%) | 검색 골든 595문항 |
| 임베딩 · 리랭커 Hit@1 | .349 → .818 · .496 → .761 | 대조학습 |
| 잘못된 거절 | **40 → 1** ("답 없음" F1 .474 → .882) | 답할 수 있는 60건 |
| 근거 없는 숫자 | **0 / 173턴** | 실모델 평가 |
| 멀티턴 대화 성공률 | **.340 → .915** | 멀티턴 시나리오 |
| 실서버 QA (운영 배포본, 12/9) | **49 / 55턴 통과** | [docs/final_eval.md](docs/final_eval.md) |

숫자마다 측정 집합 · 조건이 달라 한 점수로 합치지 않는다. 조건은 [wiki](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Home-KO)에 있다.

### 주요 아키텍처

LangGraph 그래프 하나, **supervisor 없는 단계별 판단**이다. 단계마다 LLM이 행동을 고르고 조건부 경로가 다음 노드를 정한다. 재시도 최대 1회 · 같은 검색 반복 금지 같은 루프 종료 조건은 코드에 있다. 모든 단계를 툴로 감싸 툴 span으로 채점한다.

```mermaid
flowchart LR
    Q([질문]) --> U{"understand<br/>classify_question"}
    U -->|인사 · 되묻기 · 직전 표 재사용| F
    U -->|모호 → 답과 합침| RW["rewrite<br/>rewrite_question"]
    U -->|검색| C
    RW --> C["candidates<br/>retrieve_candidates<br/>dense+BM25 → RRF → rerank1"]
    C --> P{"plan<br/>plan_tables"}
    P -->|single · multi_table| S["search<br/>search_tables<br/>LLM 선택기 + gate"]
    P -->|decompose| M["하위 질문 병렬 처리<br/>(LangGraph Send) → combine_values"]
    S -.맞는 표 없음: 재작성 후 1회 재검색.-> RW
    S --> ST["statistics<br/>summarize_stat<br/>계획 → pandas → 검사 → 문장"]
    ST --> CH["chart<br/>make_chart"] --> RV["review<br/>review_answer"] --> F(["finalize<br/>answered · refused · clarify · failed"])
    M --> CH
```

| 층 | 구성 |
|---|---|
| 검색 (실전 2) | 쿼리 재작성 → parse · condition → dense(미세조정 bge-m3) + BM25 → RRF(후보 50) → rerank1(미세조정 bge-reranker-v2-m3) → rerank2 LLM 선택기(상위 20) → gate |
| 계산 (실전 1) | judge → 계획(규칙 → LLM 빈칸 → LLM 전체 계획) → compute(pandas) → LLM 계산 검사 → 핵심 수치 → 답 문장 → verify 숫자 대조 → render |
| 에이전트 (이 저장소) | LangGraph `StateGraph` + PostgreSQL checkpointer, 멀티턴 조건 이월, 멀티쿼리 계획, 검색용 · 계산용 재작성 분리 |
| 서비스 | FastAPI SSE(단계 이벤트) · Next.js 클라이언트 · 운영자 화면 · `request_id`(= trace id)로 잇는 PostgreSQL 로그 |
| 인프라 | AWS EC2: k3s CPU 노드 2대(프론트 · 백엔드 · 운영자 화면 · PostgreSQL) + L40S GPU 노드 1대(vLLM Qwen 27B INT4 · Qwen3-8B, 임베더, 리랭커) · GitHub Actions → GHCR · Grafana · Prometheus · Jaeger |

단계별 span · 툴 · LLM · 프롬프트 지도: [docs/pipeline-tracing-map.md](docs/pipeline-tracing-map.md)

### 사용 기술

| 분야 | 기술 |
|---|---|
| LLM · 에이전트 | LangGraph, LangChain, Pydantic, vLLM(자체 서빙, OpenAI 호환 API), 상용 LLM API |
| 검색 (RAG) | 하이브리드 검색(BM25 + bge-m3 임베딩), cross-encoder 리랭커, LLM 선택기, PostgreSQL pgvector |
| 학습 | PyTorch, Hugging Face, 대조학습 |
| 데이터 · 평가 | pandas, Parquet, 계층별 골든셋과 자동 채점, LLM-as-a-judge, RAGAS |
| 관측 | OpenTelemetry, Jaeger, Grafana, Alloy, Prometheus |
| 백엔드 | FastAPI(SSE), PostgreSQL(대화 · 로그 · 피드백 · LangGraph 체크포인트), Alembic |
| 프론트엔드 | Next.js, React, TypeScript, TanStack Query, shadcn & Radix, zustand, zod, motion, Recharts, Jest, Playwright |
| 인프라 · CI | AWS EC2, k3s(2노드), Traefik, Docker · Compose, GitHub Actions, GHCR, Kubernetes Secret |
| 협업 | Git, GitHub, Linear, Notion, Slack, Claude Code |

### Wiki (한국어)

[문제 정의](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Problem-and-Principles-KO) · [검색 모듈](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Retrieval-KO) · [계산 모듈](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Calculation-KO) · [에이전트 설계](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Agent-Architecture-KO) · [신뢰성과 가드레일](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Reliability-and-Guardrails-KO) · [평가와 관측](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Evaluation-and-Observability-KO) · [서비스와 운영](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Service-and-Operations-KO) · [팀이 일한 방식](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Team-Process-KO) · [한계와 다음 단계](https://github.com/addiescode-sj/KOSIS-ai-multi-agent/wiki/Roadmap-KO)

---

## Repository layout · 디렉터리

```
backend/app/     FastAPI: /chat/stream SSE, build_agent() (service and eval entry point)
src/kosis_agent/ Agent: graph/ (LangGraph workflow, state, multi-turn), retrieval/, services/, observability/
src/kosis_store/ Storage layer (tables, logs, cleanup) and API schemas
evals/           Layered evaluation: tasks, evaluators, runners, compare (paired bootstrap)
frontend/        Next.js 16 client and admin screens
vendor/phase1/   Phase 1 calculation module (submodule)
vendor/phase2/   Phase 2 retrieval module (submodule)
deploy/ · migrations/ · inference/   k8s and deploy scripts · Alembic · GPU inference compose
plans/ · docs/   Per-task plans (options, decisions, results) · design and operations docs
```

## Quick start · 빠른 시작

```bash
git clone --recurse-submodules https://github.com/addiescode-sj/KOSIS-ai-multi-agent.git  # or: git submodule update --init
uv sync && npm install && (cd frontend && npm install)
cp .env.example .env        # fill in model endpoints and keys
bash scripts/verify.sh      # offline checks (pytest, type checks)
docker compose up --build   # backend :8000, frontend :3000, postgres(+pgvector) :5432
```

- Data (`data/`) is not in the repo or Docker images; compose mounts it read-only. · 제공 데이터(`data/`)는 저장소와 이미지에 넣지 않고 compose가 읽기 전용으로 마운트한다.
- Evaluation · 평가: `PYTHONPATH=.:src:vendor/phase2/src:vendor/phase1:vendor/phase1/src uv run python -m evals.run_eval --layer {l0,l1,l2,l012,l3,e2e} --stage <TASK-ID>-<slug>`
- Working rules · 작업 지침: [CLAUDE.md](CLAUDE.md) · tasks · 태스크: [TASK.md](TASK.md) · handoff · 인계: [docs/current-state.md](docs/current-state.md)

## Team · 팀

| 이름 | Role · 역할 |
|---|---|
| 이선주 | AI evaluation engineering, product engineering · AI 평가 엔지니어링, 프로덕트 엔지니어링 |
| 전민기 | AI engineering · AI 엔지니어링 |
| 임도유 | Data engineering · 데이터 엔지니어링 |
| 김병석 | Backend and infrastructure · 백엔드 및 인프라 |
