# 파이프라인 지도: span · 툴 · LLM · state · 프롬프트 (T3-70 기준, 2026-11-29)

> 이 문서는 한 턴이 **어떤 span으로 찍히는지**, **어느 단계가 어떤 이름의 툴로 감싸져 있는지**, **LLM이 어디서 개입하는지**를 한눈에 보도록 정리한다. 툴 명세, AgentState 구조, 프롬프트가 어디에 어떻게 쓰여 있는지도 함께 정리한다.
> 노드별 판단 규칙의 배경은 [react-agent-architecture.md](react-agent-architecture.md), 결정 과정은 [plans/T3-70.md](../plans/T3-70.md)에 있다.
> 코드: [main_graph.py](../src/kosis_agent/graph/main_graph.py) · [step_tools.py](../src/kosis_agent/graph/step_tools.py) · [retrieval/search.py](../src/kosis_agent/retrieval/search.py) · [observability/tracing.py](../src/kosis_agent/observability/tracing.py) · 채점 [evals/evaluators/agent/](../evals/evaluators/agent/)

## 1. 한눈에 보기

### 1-1. 한 턴의 흐름 (그래프 노드 → 툴 → LLM)

주황 = LLM 호출, 초록 = 툴(`execute_tool <name>` span), 파랑 = 그래프 노드 span, 회색 = 툴 안에서 도는 실전 1·2 노드.

```mermaid
flowchart TD
    Q([사용자 질의]) --> U

    subgraph U["understand 노드"]
        direction TB
        PF["execute_tool retrieve_candidates<br/>(미리 검색, 옆 스레드)"]:::tool
        CQ["execute_tool classify_question"]:::tool
        CQ --> J1["chat qwen3-8b<br/>Judge.understand"]:::llm
        CQ -.규칙 판단 못 한 이월.-> J2["chat INTERPRETER_MODEL<br/>이월 해석 read_turn"]:::llm
        CQ -.규칙 보류 분해.-> J3["chat INTERPRETER_MODEL<br/>분해 split_question"]:::llm
        CQ -.규칙 분해 검토.-> J4["chat qwen3-8b<br/>Judge.split"]:::llm
    end

    U -->|template · clarify| F
    U -->|rewrite| RW
    U -->|search| C
    U -->|reuse: 직전 표| ST
    U -->|chart_only| CH
    U -->|하위 질문 2개 이상| MU

    subgraph RW["rewrite 노드 (최대 2회)"]
        RQ["execute_tool rewrite_question"]:::tool --> J5["chat qwen3-8b<br/>Judge.rewrite + Judge.sufficiency"]:::llm
    end
    RW -->|충분| C
    RW -->|2회 불충분| F

    subgraph C["candidates 노드"]
        RC["execute_tool retrieve_candidates<br/>(미리 찾은 같은 질문이면 생략)"]:::tool --> P2A["parse → condition → embed →<br/>retrieve_dense · retrieve_bm25 → fuse → rerank1"]:::inner
    end

    C --> S
    subgraph S["search 노드"]
        STOOL["execute_tool search_tables"]:::tool --> R2["rerank2"]:::inner --> R2L["chat STAGE2_MODEL<br/>(Qwen 27B, 복원 span)"]:::llm
        STOOL --> G["gate"]:::inner
    end
    S -->|no_item 거절, 1회| RW
    S -->|거절·표 없음| F
    S -->|found| ST

    subgraph ST["statistics 노드"]
        SS["execute_tool summarize_stat"]:::tool --> JD["judge · plan_rules"]:::inner
        JD --> PF1["plan_fill_llm"]:::inner --> L1["chat HCX analyze.llm_fill(_retry)"]:::llm
        PF1 --> PW["plan_write_llm"]:::inner --> L2["chat HCX analyze.llm_plan(_retry)"]:::llm
        PW -->|계획 실패| FB["fallback_chatbot"]:::inner --> L4["chat HCX fallback_chatbot<br/>(LLM이 숫자를 씀)"]:::llm
        JD --> CP["compute (pandas)"]:::inner
        PF1 --> CP
        PW --> CP
        CP --> CL["compose_llm"]:::inner --> L3["chat HCX compose"]:::llm
        CL --> V["verify → render"]:::inner
    end
    ST -->|표 불일치, 이월 턴| C
    ST -->|answered| CH
    ST -->|거절·되묻기| F

    subgraph CH["chart 노드"]
        MC["execute_tool make_chart<br/>(차트를 요청한 턴만)"]:::tool
    end
    CH --> RV
    subgraph RV["review 노드"]
        RA["execute_tool review_answer"]:::tool
    end
    RV --> F

    subgraph MU["질의 분해 (T3-126: Send 분기)"]
        M1["sub_search × N (Send)<br/>retrieve_candidates → search_tables"]:::tool --> MJ["multi_join<br/>같은 표·composite 판단"]:::node
        MJ --> M2["sub_answer × N (Send)<br/>summarize_stat → review_answer"]:::tool --> M3["multi_merge<br/>combine_values(합칠 때만)"]:::tool
    end
    MJ -->|원문 한 번으로 답함| CH
    MU --> F
    F["finalize 노드<br/>outcome · 고정 문장 · settle"]:::node --> A([답])

    classDef llm fill:#f6c89f,stroke:#c0631c,color:#000
    classDef tool fill:#bfe3c5,stroke:#2f8a46,color:#000
    classDef inner fill:#e4e4e4,stroke:#888,color:#000
    classDef node fill:#c7dcf5,stroke:#2f6db3,color:#000
```

### 1-2. "질의 → 분류 → 검색 → 계산 → 답 문장" 대응표

| 머릿속 단계 | 노드 | 툴 | LLM | 채점 부류 (§5) |
|---|---|---|---|---|
| 질문 분류 | `understand` | `classify_question` | Qwen3-8B(판단·분해 검토), `INTERPRETER_MODEL`(규칙이 못 정한 이월·분해만) | 선택 |
| 질문 다시 쓰기 | `rewrite` | `rewrite_question` | Qwen3-8B ×2(재작성·충분성) | 선택 |
| 검색 ① 후보 | `understand`(미리 검색) · `candidates` | `retrieve_candidates` | 없음(임베딩·cross-encoder는 생성 모델 아님) | 선택 |
| 검색 ② 고르기·검수 | `search` | `search_tables` | rerank2 = `STAGE2_MODEL`(Qwen 27B) | 선택 |
| 계산 + 답 문장 | `statistics` | `summarize_stat` | HCX-DASH-002: 계획 채우기·쓰기, 답 문장(compose), 폴백 | 결과 |
| 차트 | `chart` | `make_chart`(요청한 턴만) | 없음 | 결과 |
| 하위 답 합치기 | `multi_merge` (T3-126 전 `multi`) | `combine_values` | 없음 | 결과 |
| 검수 | `review` | `review_answer` | 없음 | 선택 |
| 마무리 | `finalize` | 없음 | 없음 | — |

- **답 문장은 `summarize_stat`(실전 1) 안에서 만들어진다.** 에이전트는 문장을 쓰지 않는다. 예외는 코드 고정 문장(인사·되묻기·표 없음)뿐이다.
- **숫자는 실전 1 `compute`(pandas)와 `combine_values`가 계산한다.** 유일한 예외는 실전 1 `fallback_chatbot`(계획 실패 시 LLM이 숫자를 씀, `numbers_origin="model"`)이다. 이 경로의 숫자는 §5의 `llm_number_hallucination`으로 검사한다.
- **툴로 감싸지 않은 것**(사용자 확인, T3-70): `finalize`·`research_node`·`next_table`은 상태를 옮기는 배선이다. 차트 패스스루(요청하지 않은 턴에 실전 1 ChartSpec을 그대로 넘김)는 dict 변환 한 줄이다. 차트 자체는 `summarize_stat` 안 실전 1 `chart` 노드 span에 있다.

## 2. span 구조

### 2-1. span이 만들어지는 경로

모든 span은 LangChain 콜백 하나 `LiveSpans`가 연다(서비스·평가 공용, service.name `kosis-agent`).

| 경로 | 시점 | span |
|---|---|---|
| A. 실시간 콜백 | 실행 중 | `invoke_agent`(턴 루트), 그래프 노드, `execute_tool <name>`, 실전 1·2 그래프 노드, LangChain chat model(`chat qwen3-8b` 등) |
| B. 실전 1 단계 기록 복원 | `summarize_stat`이 끝난 뒤 `StatOutput.spans`에서 | `analyze.rules`, `analyze.llm_pick`(T3-86), `analyze.llm_fill(_retry)`, `analyze.llm_plan(_retry)`, `event_lookup`, `compose`, `fallback_chatbot` |
| C. rerank2 복원 | `search_tables`가 끝난 뒤 `SearchOutput.spans`에서 | `chat <STAGE2_MODEL>` |

B·C가 필요한 이유는 실전 1 HCX와 실전 2 rerank2가 urllib로 직접 불려서 콜백이 오지 않기 때문이다. LLM 호출 수·토큰·비용은 `gen_ai.operation.name == "chat"`인 span(A·B·C 모두)을 센다.

**T3-70에서 바뀐 B 경로:**
- 복원 기록은 **같은 일을 한 실시간 노드 span의 자식**으로, 그 노드의 시작 시각 기준으로 놓는다(`STEP_NODES`). 대응은 `analyze.llm_fill → plan_fill_llm`, `analyze.llm_plan → plan_write_llm`, `compose → compose_llm` 등이다. 그전에는 툴 span 아래 형제로 붙었고, 실전 1 내부 시계 때문에 실제보다 약 100 ms 앞당겨 그려졌다.
- `analyze.rules`의 `error`는 "규칙이 못 세워서 LLM에 넘김"이다. ERROR로 찍지 않고 `kosis.step.handoff=true`를 붙인다(`HANDOFF_STEPS`). 그래서 compare report의 "error span이 있는 턴"이 실패율처럼 부풀지 않는다.
- T3-86(`STAT_COND_FILL`=values·full, 기본 off면 없음): 규칙이 못 읽은 말을 표의 이름과 짝짓는 호출 `analyze.llm_pick`(최대 1회)이 `plan_rules` 노드 아래 `analyze.rules` 다음에 붙는다. `analyze.rules`에 `cond_fill`·`pick.status·basis·error·axes·refused·left_open`이 남고, 질문에서 온 `pick.words·pairs·none·sentence·skipped`는 `STAT_FILL_LOG=on`일 때만 남는다. 실전 1 route 값 `rules+pick`(짝을 계획에 반영), `rules+cond`(순위 축·항목이 열려 계획 작성으로 갔으나 실패해 규칙 계획으로 답함)가 더해진다.
- T3-87(`STAT_ASK_KIND`=label·full, 기본 off면 없음): label은 span을 바꾸지 않는다(분류 이름에 든 "1순위" 같은 말을 순위로 읽지 않고, 두 칸이 이미 %인 비교의 "비율"을 배수로 읽지 않음). full은 `STAT_CONFIDENCE`가 model·model_wide일 때만 비율 점검을 하고(off·note면 label과 같음), 걸린 계획은 `plan_write_llm`으로 간다: 규칙 계획은 `analyze.rules`의 `opened`에 세고, fill 계획은 `analyze.llm_fill` 다음에 `analyze.llm_plan`이 붙는다. 모델 계획이 실패하거나 되묻거나 %를 내지 못하면 처음 계획으로 답하고 실전 1 route 값이 `rules+rate`·`llm_fill+rate`가 된다.

### 2-2. 한 턴의 span 트리 (답한 턴, 미리 검색 켬)

```
invoke_agent                                   kosis.outcome = answered
├─ understand
│  ├─ execute_tool retrieve_candidates        result.prefetch = true (옆 스레드)
│  │  └─ parse · condition · embed · retrieve_dense · retrieve_bm25 · fuse · rerank1
│  └─ execute_tool classify_question          result.intent = search, sub_questions, reused_table …
│     └─ chat qwen3-8b                         Judge.understand
├─ candidates                                 미리 찾은 결과를 기다려 씀 (툴을 다시 부르지 않음)
├─ search
│  └─ execute_tool search_tables
│     ├─ rerank2 ─ chat <STAGE2_MODEL>
│     └─ gate
├─ statistics
│  └─ execute_tool summarize_stat
│     ├─ judge
│     ├─ plan_rules ─ analyze.rules            (handoff, ERROR 아님)
│     ├─ plan_fill_llm ─ analyze.llm_fill      chat HCX-DASH-002
│     ├─ compute · caveats · chart
│     ├─ compose_llm ─ compose                 chat HCX-DASH-002
│     └─ verify · compose_done · render
├─ chart                                      (요청하지 않은 턴: 툴 없음)
├─ review
│  └─ execute_tool review_answer
└─ finalize
```

검색까지 가지 않는 턴(template·clarify)에서는 `understand` 아래 미리 검색 호출이 **버려진 호출**로 남는다. `finalize`의 `settle()`이 그 검색이 끝나기를 기다리므로 finalize 시간이 길어 보인다. 이 낭비는 §5 `wasted_candidate_turns`로 센다.

### 2-3. Jaeger 화면 · report 워터폴 · compare 집계가 다르게 보이는 이유

- **같은 span, 다른 그림.** report 워터폴은 시작 시각순 목록에 깊이만큼 들여쓰기를 하고, Jaeger는 부모-자식 트리로 그린다. compare의 `jaeger_ops.json`은 이름별 집계라서 툴 안의 노드를 `<툴> › <노드>`로 묶는다(`summarize_stat › plan_fill_llm`).
- **이름 체계가 셋이다.** 에이전트 노드는 `graph.add_node` 이름이고 Python 함수 이름이 아니다. 실전 2 검색 노드(`parse` … `gate`)는 `vendor/phase2/src/kosis_rag/graph/search.py`, 실전 1 노드와 기록 이름은 `vendor/phase1/kosis_chat/graph/build.py`·`graph/spans.py`에 있다.
- **l3·e2e report의 경로 칩**은 실전 1 원본 기록(`StatOutput.spans`)과 별도 `NodeSpans` 콜백으로 그린다. 그래서 칩 이름(`analyze.*`, `compose`)은 Jaeger 트리와 다르다.
- Jaeger 막대 안의 검은 선은 오류가 아니라 critical path다. `kosis-agent` 접두어는 service.name이다.

## 3. 툴 명세

모든 툴은 `@tool(response_format="content_and_artifact")`이고, 노드가 `call_tool()`로 ToolCall 형태로 부른다. **content**는 span의 `gen_ai.tool.call.result`로 기록되고 채점기가 읽는 값이다. **artifact**는 노드만 쓰는 객체다. 툴 설명(docstring)은 LLM에게도 보이므로 한국어로 쓴다.

| 툴 | 위치 | 인자 | content (채점이 읽음) | artifact | LLM | 부류 |
|---|---|---|---|---|---|---|
| `classify_question` | `graph/step_tools.py` | `question`, `previous_question`, `previous_table`, `pending_question` | 이번 턴 상태에 덮어쓸 필드: `intent`(template·clarify·rewrite·search), `template`, `missing`, `resolved_question`, `interpreted_by`, `reused_table`, `carried_over`, `chart_requested`, `chart_type`, `chart_only`, `sub_questions`, `combine_op`, `split_by`, `rewrite_source`, `refusal_reason`, `trace` | content와 같은 dict | Qwen3-8B, 해석 LLM | 선택 |
| `rewrite_question` | `graph/step_tools.py` | `source`(원 질문·되묻기 답), `feedback` | `question`, `by`(llm·rule), `thought`, `sufficiency`(sufficient·retry), `sufficiency_by`, `sufficiency_thought`, `missing` | 같음 | Qwen3-8B ×2 | 선택 |
| `retrieve_candidates` | `retrieval/search.py` | `question` (+ config metadata `kosis.prefetch`) | `question`, `prefetch`, `deferred`(나눠 돌 수 없는 가짜 검색), `n_candidates`, `candidates`(키 상위 10) | `SearchState`(후보까지) | 없음 | 선택 |
| `search_tables` | `retrieval/search.py` | `question` | `SearchOutput` JSON: `route`(found·refuse), `picked`, `candidates`, `refusal_reason`, `refusal_text`, `spans` | `SearchOutput` | rerank2 | 선택 |
| `summarize_stat` | `services/statistics.py` | `question`, `table_key`, `period_start`, `period_end`, `regions`, `dimensions`, `table_keys`(함께 읽을 표 2~3개) | `StatAnswer` JSON: `outcome`, `text`, `result.facts`, `refusal`, `source`, `numbers_origin`(code·model·none), `numbers_verified`, `default_applied` … | `StatOutput`(답 + ChartSpec + 단계 기록 spans) | HCX | 결과 |
| `make_chart` | `services/chart.py` | `table_key`, `chart`(ChartSpec), `chart_type` | `table_key`, `chart_type`, `kind`, `drawn`, `note` | 그린 차트 dict | 없음 | 결과 |
| `combine_values` | `services/combine.py` | `op`(diff·sum·ratio), `answers`(StatAnswer 2개) | `op`, `value`, `unit`, `inputs`, `reason` | 같음 | 없음 | 결과 |
| `review_answer` | `graph/step_tools.py` | `text`, `source`, `numbers_verified`, `chart_drawn`, `chart_available` | `text`(출처 줄이 없으면 코드 citation을 붙인 것), `review`({source, chart, numbers_verified}), `ok`, `thought` | 같음 | 없음 | 선택 |

- `summarize_stat`의 조건 인자 4개는 실전 1에 넘기지 않는다. 실전 1은 질문 문장에서 조건을 직접 읽는다. 이 인자들은 "어떤 조건으로 물었나"의 기록이자 파라미터 정확도 채점 대상이다.
- 미리 검색(`kosis.prefetch`)은 진행 이벤트를 바로 내지 않고, 결과를 보관함에 두지 않는다. `candidates` 노드가 같은 질문이면 그 결과를 꺼내 쓰고 툴을 다시 부르지 않는다. 그래서 같은 질문의 검색은 호출 1회다.

## 4. AgentState 구조

`graph/state.py`. checkpointer가 `thread_id`마다 턴 사이에 잇는다. 실전 1·2 내부 상태는 저장하지 않는다(`runtime.without_checkpointer`).

| 묶음 | 필드 | 누가 쓰나 |
|---|---|---|
| **대화 상태** (턴을 넘어 남음) | `messages`, `active_table`(다음 턴의 "그 표"), `active_question`(이월의 기준 문장), `active_chart`(차트만 다시 그릴 데이터), `search`(마지막 검색), `pending_clarify`(되물은 원 질문) | finalize, search |
| **분류 결과** (classify_question content) | `intent`, `template`, `missing`, `resolved_question`, `interpreted_by`, `reused_table`, `carried_over`, `chart_requested`, `chart_type`, `chart_only`, `sub_questions`, `combine_op`, `split_by`, `rewrite_source`, `refusal_reason` | understand |
| **재작성** | `rewrite_feedback`, `rewrite_tries`(최대 2), `rewritten`, `researched`(no_item 재검색 1회) | rewrite, rewrite_after_search |
| **검색** | `search_question`(후보를 찾은 문장 = search_tables 인자), `fallback_searched`, `degraded`(rerank2 실패) | candidates, search |
| **계산·답** | `attempts`(표마다 {key, outcome, reason}), `stat`(StatOutput), `table_key`, `sub_results`, `combined` | statistics, multi_join, multi_merge |
| **질의 분해 워커** (T3-126, 리듀서 키: 턴 시작에 비움) | `sub_found`(검색 투영: 표·거절 이유, SearchOutput은 싣지 않음), `sub_done`(하위 답·attempts) | sub_search, sub_answer |
| **차트·검수·마무리** | `chart`, `chart_note`, `review`, `answer_text`, `outcome`(answered·refused·clarify·failed) | chart, review, finalize |
| **판단 기록** | `trace`: 단계별 {step, action, by, thought} (SSE·UI에 보임, 턴마다 비움) | 모든 판단 단계 |

## 5. 평가가 읽는 것과 채점 규칙

### 5-1. 툴 세 부류 (T3-70, 사용자 규칙)

| 부류 | 툴 | 안 부르면 | 골든에 없는데 부르면 |
|---|---|---|---|
| **필수** | 골든 `expect.tools`에 있는 툴 | `missing_call` | — |
| **선택** (정보를 모으거나 판단만, 사용자에게 나가는 결과 없음) | `classify_question`, `rewrite_question`, `retrieve_candidates`, `review_answer`, `search_tables` | (골든에 있으면 missing_call) | **감점 없음** |
| **결과** (사용자에게 숫자·문장·차트를 내보냄) | `summarize_stat`, `make_chart`, `combine_values` | (골든에 있으면 missing_call) | **`extra_call`**. 예: 표로 답할 수 없는 질문에 계산·답 문장을 씀, 거절해야 할 턴에 차트를 그림 |

- 순서(`wrong_order`)는 골든 툴이 정답 순서로 나오는지만 본다. 선택 툴이 사이에 끼어도 된다.
- 단계 툴(선택 중 search_tables 제외)은 다른 채점기(상태·거절·수치·차트·답)에 들어가기 전에 뺀다(`action_calls`). 그래서 "툴을 하나도 안 불렀으면 거절" 같은 기존 판정은 그대로다.
- 단계 툴은 `evaluators/agent/steps.py`가 따로 읽는다. 감점은 없다.
  - 턴당 단계 호출 수(`step_calls_per_turn`)
  - 버려진 후보 검색(`wasted_candidate_turns`: search_tables가 쓰지 않은 retrieve_candidates가 있는 턴)
  - 분류 라벨(`reading`·`sub_questions`·`op`): 최종 state가 아니라 `classify_question` 기록에서 읽는다

### 5-2. 오류 유형 변경

- **"LLM이 계산식(계획)을 대신 썼다"는 오류가 아니다.** `analyze.rules` handoff, `analyze.llm_fill`, `analyze.llm_plan`은 정상 경로다.
- **새 오류 `llm_number_hallucination`**: LLM이 숫자를 쓴 답(실전 1 `numbers_origin="model"`, 계산 모듈 건너뜀)에 다음 어디에도 없는 숫자가 있으면 오류다.
  - 답한 표의 값(Parquet value, 반올림 허용)
  - 표의 라벨(기간·항목·분류 이름 속 숫자: "1세대")
  - 대화의 질문 숫자, 문장의 연도
  
  LLM이 직접 계산한 값(비율·차이)도 셀에 없으므로 잡힌다. 실전 1이 검증하지 않은 숫자이기 때문이다(`ponytail:` 주석에 한계와 개선 방향을 적어 둠). `evals.compare` 가드레일 위반에도 들어간다.
- 지표: `llm_number_turns`(LLM이 숫자를 쓴 턴), `llm_hallucination_turns`. report·A/B report에 표시된다.

### 5-3. 재채점으로 본 규칙 변경 효과 (T3-03 e2e 120턴, 같은 run을 새 채점기로 다시 채점)

| run | 턴 통과 | 툴 선택 | extra_call (툴별) | LLM이 숫자를 쓴 턴 | 숫자 환각 턴 |
|---|---|---|---|---|---|
| base 기존 채점 | 14.2% | 65.0% | search_tables 6 · summarize_stat 5 · combine_values 2 | — | — |
| base 새 채점 (`20261129-111320-T3-70-regrade-t303-base`) | 14.2% | 65.8% | summarize_stat 5 · combine_values 2 | 18 | 5 |
| after 기존 채점 | 10.0% | 44.2% | search_tables 4 · summarize_stat 2 · combine_values 2 | — | — |
| after 새 채점 (`20261129-111324-T3-70-regrade-t303-after`) | 10.0% | 45.0% | summarize_stat 2 · combine_values 2 | 7 | 2 |

환각으로 잡힌 예: H043은 "306181 − 299659 = 6802명"이라고 썼지만 실제 차이는 6522다(LLM 산술 오류). H031은 LLM이 직접 합산한 비율 "42.8%"를 썼다. 표의 분류 이름 숫자("1세대")는 라벨 허용 규칙을 넣은 뒤 오탐에서 빠졌다.

새 그래프(단계 툴)를 실제로 돌리는 실측(e2e 120, `evals.compare` base = main)은 GPU 서버를 써야 해서 아직 하지 않았다. 결과는 [plans/T3-70.md](../plans/T3-70.md) Result에 기록한다.

## 6. 프롬프트

모든 LLM 출력은 **JSON 한 줄**로 받아 Pydantic 모델로 검증한다. `with_structured_output`·tool calling은 쓰지 않는다. 경량 Qwen 서버의 tool calling 지원이 확인되지 않았고, HCX는 해당 파라미터를 400으로 거절했기 때문이다. 형식이 틀리거나 장애가 나면 판단을 버리고 규칙 경로로 간다(`react.safe`).

### 6-1. 에이전트 판단 (Qwen3-8B, `graph/react.py`)

공통 시스템 문장 `role()`:
> 너는 국가데이터처(KOSIS) 통계표 검색 챗봇의 판단 단계다. 올해는 {코드가 넣는 연도}년이다. 색인에는 인구·출생·사망·혼인·가구·고용·물가·소득 등 국가 통계표가 있고, 장래인구추계처럼 먼 미래 연도의 추계·전망 표와 시나리오도 있다. 통계 용어·분류명이 낯설어도 오타나 없는 말로 보지 마라. 숫자를 만들거나 질문에 없는 지역·연도·지표를 덧붙이지 마라. 다른 말 없이 JSON 객체 한 줄로만 답하라. 키: …

키 설명은 출력 모델 필드의 `description`에서 코드가 만든다(`_schema`). 그래서 프롬프트와 검증 계약이 한곳에 있다.

| 판단 | 출력 모델 (키) | 과제 문장 요지 |
|---|---|---|
| `Judge.understand` | `UnderstandStep` (thought, action: template·clarify·rewrite·search, kind, missing: 지표·지역·기간) | 이어 묻는 말은 search다. 표가 있을지 판단하지 마라(검색이 거절한다). 지표가 있으면 search다. clarify는 무엇을 세는지 전혀 모를 때만 고른다. missing은 목록으로만 쓴다. 예시 2개(T3-69) |
| `Judge.rewrite` | `RewriteStep` (thought, question) | 검색용 한 문장으로 다시 쓴다. 되묻기 답을 원 질문에 채운다. 주어진 문장에 없는 낱말·숫자·지역은 금지(코드 `grounded()`가 다시 검사) |
| `Judge.sufficiency` | `SufficiencyStep` (thought, action: sufficient·retry, missing) | 이 문장으로 표를 찾아 답할 수 있는가. 지역·기간이 없어도 지표가 분명하면 sufficient |
| `Judge.split` | `SplitStep` (thought, action: keep·merge) | 규칙이 나눈 하위 질문이 서로 다른 지표면 keep, 한 지표의 항목·지역 비교면 merge |

### 6-2. 이월 해석 · 분해 LLM (`INTERPRETER_MODEL`, 규칙이 못 정한 턴만)

- `graph/context.py` `make_llm_reader`: "대화 해석기". 직전·이번 질문을 보고 후속 질문이면 독립 질문으로 다시 쓴다. 직전 질문 문장을 그대로 두고 바뀐 조건 낱말만 바꾼다. 키: `standalone_question`, `use_previous_table`, `chart_type`, `chart_only`. 예시는 `LLM_EXAMPLES`. 결과는 `verify_reading`이 낱말·숫자 근거를 검사한다.
- `graph/multiquery.py` `make_llm_splitter`: "질문 분해기". 서로 다른 지표가 섞였으면 지표마다 나누고, 같은 지표의 지역·기간 비교는 나누지 않는다. 키: `sub_questions`. 예시는 `SPLIT_EXAMPLES`. 결과는 `verify_split`이 검사한다.

### 6-3. 검색 2차 리랭커 (실전 2, `STAGE2_MODEL`)

- 파일: `vendor/phase2/src/kosis_rag/rerank/prompts/stage2-hcx-v4.md`(실전 2 라이브러리 기본, 종합은 `STAGE2_PROMPT=v4`로 켬), `stage2-hcx-v4m.md`(v4 + 함께 읽을 표 판단 `together`, T3-61), `stage2-hcx-v6m.md`(종합 기본, 값이 없으면 이것. 모델은 지표가 맞는 후보와 조건별 후보 번호만 쓰고 코드가 세어 정렬, T3-81).
- 내용: "2차 선택기". 질문과 후보 표 설명을 읽고 답에 쓸 표를 잘 맞는 순서로 나열한다. 질문에 직접 답하지 않는다. 지표가 실제로 있는 표만 고른다. 추계 표는 미래 시점 질문에만 고른다.

### 6-4. 실전 1 (HCX-DASH-002, `vendor/phase1/kosis_chat/`)

| 단계 (기록 이름) | 프롬프트 파일 | 역할 |
|---|---|---|
| 계획 채우기 `analyze.llm_fill(_retry)` | `analyze/prompts/analyze-fill-v2.md` (+ `-retry`) | 규칙이 정하지 못한 분류만 표의 코드로 채운다. 숫자 없음 |
| 계획 쓰기 `analyze.llm_plan(_retry)` | `analyze/prompts/analyze-plan-v1.md` (+ `-examples`, `-retry`) | 질문을 계산 블록 계획(select → 계산)으로 옮긴다. "숫자는 쓰지 않습니다. 계산은 코드가 합니다" |
| 여러 표 계획 | `analyze/prompts/analyze-plan-multi-v1.md` (+ `-examples`) | 표 2~3개에 걸친 계획 (T1-30) |
| 사건 조회 `event_lookup` | `analyze/prompts/event-lookup-v1.md` | 사건 시점 조회 |
| 답 문장 `compose` | `compose/prompts/compose-v2.md` (+ `-example`, `-retry`) | 코드가 계산한 사실을 `{f번호}` 자리표시로만 넣어 문장을 쓴다. 숫자를 직접 쓰지 않는다. `verify`가 검사한다 |
| 폴백 `fallback_chatbot` | `legacy/compact_v2.py` (compact-v2 챗봇) | 계획이 실패했을 때 표를 보고 직접 답한다. **LLM이 숫자를 쓰는 유일한 경로**(`numbers_origin="model"`) |

## 7. 개선 후보 반영 결과 (직전 판의 6장)

| 후보 | 결과 |
|---|---|
| 미리 검색 시간이 엉뚱한 노드에 잡힘 | **반영.** 미리 검색이 `execute_tool retrieve_candidates`(result `prefetch: true`) span이 되어 이름으로 구분된다. candidates·finalize의 대기 시간은 그대로 노드 시간에 보인다(대기 자체가 사실이므로) |
| 평가 `retrieve_ms`에서 후보 검색이 빠짐 | **반영.** `retrieve_ms` = `retrieve_candidates` + `search_tables` 툴 span 합(버려진 미리 검색 포함) |
| 실전 1 복원 span의 시각 어긋남·중복 이름 | **반영.** 복원 기록을 같은 일을 한 실시간 노드의 자식으로, 노드 시작 기준으로 놓는다(§2-1) |
| 판단(Action)이 span에 없음 | **반영.** `classify_question`·`rewrite_question`·`review_answer` 툴 결과에 판단이 남는다 |
| error span 지표 오독 | **반영(사용자 지시대로 재정의).** `analyze.rules` handoff는 ERROR가 아니다. 대신 LLM 개입 뒤 숫자 환각을 `llm_number_hallucination`으로 정의했다(§5-2) |
| rerank2 꺼짐 기록 | **제외.** 해결됨(사용자 확인) |
