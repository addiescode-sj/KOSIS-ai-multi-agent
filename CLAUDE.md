# KOSIS 통계 AI 서비스 — 종합 프로젝트 (통계 AI 에이전트) 작업 지침

멋쟁이사자처럼 AI NLP 부트캠프 6기 팀 프로젝트. 국가데이터처(KOSIS) 통계표를 대상으로
**실전 1(수치 요약 모듈) → 실전 2(통계표 검색 챗봇) → 종합(툴 호출 에이전트 + 시각화)**을 만든다.
이 레포는 **종합**이다. 실전 1([KOSIS-ai-nlp-summary](https://github.com/addiescode-sj/KOSIS-ai-nlp-summary))은 `vendor/phase1`,
실전 2([KOSIS-ai-RAG](https://github.com/addiescode-sj/KOSIS-ai-RAG))는 `vendor/phase2` submodule로 들어 있고, 다시 짜지 않고 import해서 쓴다.
로드맵·마일스톤·담당은 Linear [종합 프로젝트](https://linear.app/kosis-ai-08/project/종합-프로젝트-045c4bbf9eb0/overview),
태스크는 [TASK.md](TASK.md), 세션 인계는 [docs/current-state.md](docs/current-state.md).

## 0. 작업 절차 (필수 — hook으로 강제됨)

모든 TASK는 `plan-gate` skill(`/plan-gate`)로 진행한다. 산출물부터 만들지 않는다.

1. **Pick** — TASK.md에서 태스크를 `[~]`로 바꾸고 브랜치 `T3-01-slug` 생성
2. **Plan** — `plans/<TASK-ID>.md`에 수행 아이디어와 옵션 A/B/C 작성
   (옵션마다 예상 성능 향상 수치 + 실질 반영 이점 + 비용·리스크)
3. **Verify** — Verify 체크리스트를 모두 통과시키고, 독립 리뷰(서브에이전트) 결과 반영
4. **Decide** — 사용자에게 옵션 선택을 받아 `status: approved` 기록
5. **Implement** — 선택한 옵션만 구현
6. **Measure** — 같은 평가셋으로 전→후 수치를 plan의 `## Result`와 TASK.md에 기록, `[x]` 처리

`.claude/hooks/plan_gate.py`가 승인된 plan 없이 `plans/`, `TASK.md`, `CLAUDE.md`, `.claude/` 밖의
파일을 수정하면 차단한다. 우회하지 말 것 (Bash로 파일 쓰기 포함).
TASK.md를 고치면 `.claude/hooks/linear_sync.py`가 `T3-xx` 제목으로 Linear 이슈의 제목·설명·상태를 덮어쓴다
(`.env`에 `LINEAR_API_KEY`·`LINEAR_TEAM_KEY`가 있을 때만). 설명을 Linear에서 길게 쓴 이슈는 TASK.md 문구가 이긴다.

## 1. 평가 기준 (모든 판단의 기준)

데이터 정확성 > 예외 처리 > 질의 이해 > 기능 완성도 > 응답 품질 > 기술 설계 > 결과 검증.
과제에 합격 점수는 없다. **"무엇을 바꿔서 몇 → 몇"**을 남기는 것이 결과물이다.
종합 핵심 지표: **툴·파라미터 정확도, 최종 수치 정확도, 멀티턴 성공률, 요청당 비용·지연**.
어떤 도구나 모델이든 골든셋 수치로 전→후를 보인 뒤 채택한다. 도입 자체는 성과가 아니다.
전→후 비교는 baseline = 실험 시점 main으로 같은 세션에서 돌리고, `python -m evals.compare`(짝 bootstrap 95% + 미리 정한 채택 규칙, `evals/README.md` 11장, T3-63)의 판정을 따른다.

## 2. 설계 원칙

- **숫자는 코드(pandas)가 계산하고 LLM은 문장만 쓴다.** LLM이 만든 숫자는 버그다.
- 모든 답에 출처: `KOSIS / 조사명 / 통계표명 (+링크)`. 표 ID는 툴 호출 전 과정에서 보존한다.
- 자료가 없으면 지어내지 말고 없다고 말한다 (범위 밖·기간/주기 불일치 포함).
- 노드·툴 입출력은 Pydantic 계약을 유지한다: 공용 `kosis_ai.schemas`(실전 1), 검색 `kosis_rag.schemas`(실전 2). 깨는 변경은 plan에 명시하고 승인받는다.
- 툴 (T3-01): `search_tables`(실전 2) · `summarize_stat`(실전 1) · `make_chart`(T3-02, 실전 1 차트 모듈로 ChartSpec을 요청 종류로 다시 그림, Vega-Lite 없음) · `combine_values`(T3-28, 표가 다른 두 하위 답의 숫자를 코드가 합침).
  단계 툴 (T3-70): `classify_question`(understand) · `rewrite_question`(rewrite) · `retrieve_candidates`(실전 2 후보 몫·미리 검색) · `plan_tables`(plan, T3-102) · `review_answer`(review). 평가 감점을 피하려고 단계를 툴 밖에 숨기지 않는다.
  채점: 골든 툴 = 필수, 단계 툴·`search_tables` = 선택(감점 없음), 결과를 만드는 툴(`summarize_stat`·`make_chart`·`combine_values`)을 골든에 없는데 부르면 `extra_call`. 지도: `docs/pipeline-tracing-map.md`.
- 오케스트레이션: LangGraph StateGraph(대화 상태 유지, checkpointer). 메인 흐름은 supervisor 없는 **단계별 ReAct 판단**이다(T3-03 옵션 B, `graph/react.py`):
  understand(매 턴 Qwen이 먼저 판단, 규칙 판단 없음 — LLM 없거나 장애면 search: template 즉시 답변 | clarify 되묻기 | rewrite | search, 지시어·이월이면 직전 표 재사용. 후속 질문 규칙 `graph/followup.py`: 지표만 바꾼 이월·직전 표에 없는 시도는 조건을 채운 문장으로 새로 찾음, T3-60)
  → rewrite(재작성 문장은 원문 낱말·숫자만, Qwen 충분성 판단, 불충분이면 1회만 더) → candidates(`retrieve_candidates` 툴 = 실전 2 검색의 후보 몫 parse~rerank1, LLM 없음. understand 판단과 동시에 원문으로 미리 돌림, `AGENT_PREFETCH` 기본 켬, T3-60) → search(`search_tables` 툴 = 후보에 2차 리랭커·gate, "답할 수 있음" 검수, no_item 거절이면 재작성·재검색 1회)
  → statistics(`summarize_stat` 툴 = 실전 1) → chart → review(코드: 출처 줄·차트) → finalize(outcome: answered | refused | clarify | failed).
  에이전트 경계(T3-102): understand는 되묻기·즉답·검색만 정한다(멀티턴 해석은 남김, 표 개수는 정하지 않음). 새 질문 검색 턴은 candidates 뒤 plan(`plan_tables` 툴)이 1차 리랭커 상위 5개 표 카드 + 질의로 single | multi_table(후보 안의 표 2~3개를 실전 1 다중 표로) | decompose(분해기 하위 질문 → multi, T3-28)를 정한다(27B, 장애·후보 없음이면 규칙 분해).
  다음 단계는 단계가 고른 Action 값으로 조건부 경로가 정한다. Qwen 판단·이월 해석·분해는 모두 STAGE2 서버의 27B(생각 끔, T3-95: `AGENT_MODEL`은 읽지 않음), `AGENT_STEPS`=off|a|b(기본 b). 이월 해석은 `INTERPRETER`=llm(기본): 규칙 필터 없이 27B가 먼저 읽고 코드가 검사(`verify_reading`·`region_gap`, 상대 연도는 코드 계산), 27B 장애 때만 규칙.
  노드는 실전 1·2를 직접 부르지 않고 툴을 거친다(툴 span = agent 계층 채점 근거). 노드 안에서 실전 1·2 그래프를 부를 때는 `kosis_agent.runtime.without_checkpointer`로 부모 checkpointer를 끊는다.
  표 불일치 거절 시 다음 후보 표 재시도(`ALT_TABLE_BUDGET`)는 기본 끔이다 (재생 측정에서 틀린 표로 답한 사례, `plans/T3-23.md` Result). 성능이 낮은 단계만 에이전트로 바꾸고, 바꿀 때마다 같은 골든셋으로 "몇 → 몇"을 남긴다. ReAct 단일 / Plan-and-Execute / 멀티 에이전트를 같은 평가셋으로 비교하고 ADR로 결정한다 (T3-10).
- 필요한 것만 만든다. 구현 하나·인터페이스 하나면 추상화하지 않는다.

## 3. 디렉터리

```
backend/app/       FastAPI (main.py: /chat/stream SSE, build_agent() = 서비스·agent 평가 진입점) · server.py(서버 실행·종료 처리: 미처리 예외·SIGTERM 때 DB 연결 정리) · config.py(셸 환경 → 설정 객체). 로직은 src/
src/kosis_agent/   에이전트 (docs/research/KOSIS-RAG-Retrieval-Agent-Architecture.md 6장 구조, T3-23)
  graph/           실행 순서·분기: main_graph.py(워크플로 조립) · state.py(AgentState · ChatResult · checkpointer) · context.py(지시어·이월·차트 요청 해석: 규칙 우선, 판단 못 한 턴만 LLM, T3-27)
  retrieval/       search.py(search_tables 툴 = 실전 2 SearchModule) · README.md(검색 알고리즘이 실전 2 어디 있는지 지도)
  services/        statistics.py(summarize_stat 툴 = 실전 1) · chart.py(실전 1 차트 모듈 껍데기: ChartSpec 데이터, make_chart 툴) · parquet_repository.py(T3-17)
  observability/   tracing.py(노드·툴·LLM OTel span 콜백, 서비스·평가 공용)
  runtime.py       툴이 노드 안에서 돌 때의 규칙(stream writer, 안쪽 그래프 checkpointer 분리)
src/kosis_store/   저장 층(테이블·로그·정리 배치)과 API 요청·응답 스키마(도메인별 chat/ · feedback/ · events/ · tools/의 schemas.py). 스키마는 API만 import한다(migrate 이미지에는 에이전트 코드가 없음)
evals/             계층별 평가 모듈 (실전 2에서 복사해 이어감, T3-00): tasks/(계층마다 실행·리포트, T3-29) · datasets/(gitignored) · evaluators/(agent/ = 툴·상태·수치·답변 품질) · runners/ · reports/. 에이전트 지표는 T3-06에서 여기에 추가
frontend/          Next.js 16 (App Router) + TypeScript + Tailwind + shadcn/ui + Vercel AI SDK. 실전 2 UI에서 시작 (T3-11)
vendor/phase1/     실전 1 submodule — kosis_ai(src/), kosis_chat/, eval/, configs/model.yaml. 직접 수정 금지
vendor/phase2/     실전 2 submodule — kosis_rag(src/)만 import한다 (evals/는 이 레포 사본을 쓴다). 직접 수정 금지
plans/             태스크별 plan (옵션·검증·결정·결과 기록)
docs/              제출 문서, current-state.md
```

- 실전 1·2 코드 수정이 필요하면 해당 레포에 PR → 여기서 `git submodule update --remote vendor/phase1`(또는 phase2) 후 커밋.
  `vendor/phase1`은 실전 2가 고정한 커밋과 같게 맞춘다 (`kosis_ai.schemas` 계약 일치). 예외(T3-56, 사용자 승인): 실전 1 다중 표(T1-30)를 쓰려고 `c44151e`로 올려 실전 2 pin(`e248a45`)보다 앞선다. 실전 2 pin 갱신은 실전 2 레포 PR로 따로 한다.
- 실전 2 `backend.app`(API 모듈)은 이 레포 `backend.app`에 가려져 import되지 않는다. 실전 2는 `kosis_rag.*` 로직만 import한다.
- 두 모듈(실전 1 @`c44151e`, 실전 2 @`f569721`)은 `.env`도 환경변수도 읽지 않는다. 종합(이 레포)은 진입점에서 `.env`를 읽고(`kosis_agent.envfile`, 셸 값 우선), `backend/app/config.py`가 환경변수를 읽어
  실전 2 `IndexSpec`·`SearchOptions`·`LLMConfig`와 실전 1 `LLMConfig`(다른 클래스)로 넘긴다. 데이터는 `<KOSIS_WORKSPACE>/data` 하나.
  실전 2 결과의 `picked[0].key`(tables.csv 키)를 실전 1에 넘긴다(`tbl_id` 아님).

## 4. 코딩 규칙

- 코드·주석·식별자는 영어. 문서(md)는 한국어.
  예외(T3-23, 사용자 결정): `src/kosis_agent/` 아래 파일과 `tests/test_workflow.py`는 리뷰를 위해 주석·docstring을 한국어로 쓴다(식별자는 영어). 툴 설명(docstring)은 LLM에게도 보이므로 한국어로 둔다.
- Python 3.12 (`uv`, `.python-version`), Pydantic v2, pandas, pytest. 비밀값은 `.env` — 커밋 금지.
- 셋업: `git submodule update --init && uv sync && npm install && (cd frontend && npm install) && cp .env.example .env`
  (`--recursive` 불필요: 실전 2 안의 phase1 사본은 쓰지 않는다)
- 실행: 백엔드 `PYTHONPATH=.:src:vendor/phase2/src:vendor/phase1:vendor/phase1/src uv run uvicorn backend.app.main:app --reload`,
  프론트 `cd frontend && npm run dev`, 전체 `docker compose up --build` (Jaeger: `--profile obs`)
- import 경로: `pytest.ini`의 `pythonpath = . src vendor/phase2/src vendor/phase1 vendor/phase1/src`.
- 평가: `PYTHONPATH=<위와 같음> uv run python -m evals.run_eval --layer {l0,l1,l2,l012,l3,e2e} --stage <TASK-ID>-<slug>`. 채점은 결정적 코드가 한다. 실행 결과(`evals/reports/<run>/`)는 커밋하지 않고, `ops_history.jsonl`(집계만)은 커밋한다.
- 검증: `bash scripts/verify.sh` (오프라인 pytest + 하네스·프론트 타입체크 + 데이터 미추적 확인). CI(GitHub Actions)도 같은 스크립트를 돈다.
- 제공 데이터는 `data/`(gitignored)에 두고 Docker 이미지에 넣지 않는다 (compose가 읽기 전용 마운트).
- 비자명한 로직(툴 선택·계산·채점)은 pytest 하나 이상을 남긴다.
- frontend는 Next.js 16 — 코드 작성 전 `frontend/AGENTS.md` 지침대로 `node_modules/next/dist/docs/`를 확인한다.
- frontend 화면·컴포넌트는 `frontend/DESIGN.md`(Light Glow 디자인 명세, T3-71)를 따른다. 색은 의미 토큰만 쓰고, `python scripts/ui_tokens_check.py --fail`로 대비·금지 색 클래스를 확인한다.
- frontend 라우트 세그먼트(`page.tsx`가 있는 폴더)마다 `loading.tsx`·`error.tsx`를 두고, 로딩은 Suspense fallback·`isPending` 분기 모두 `DotLoader` 하나로 보여 준다(`frontend/AGENTS.md` "라우트 세그먼트", `lib/ui/route-boundaries.test.ts`가 검사).
- frontend 컴포넌트는 한 파일에 하나만 둔다(PR #32 리뷰). 공통 계약 타입은 `frontend/types/`, zod 스키마는 쓰는 곳 가까이(`lib/chat/`·`lib/search/`·라우트 폴더). 단위 테스트는 Jest(`cd frontend && npx jest`).
