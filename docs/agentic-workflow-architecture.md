# 에이전틱 워크플로 · 툴 설계: 멀티턴과 멀티쿼리 (확정 아키텍처)

> **대상:** 이 프로젝트를 처음 보는 팀원. "질문 하나가 들어오면 무엇이 어떤 순서로 돌고, 왜 그렇게 만들었는가"를 이 문서 하나로 파악하는 것이 목표다.
> **기준:** main `c931191` (2026-12-08). T3-03(단계별 ReAct) · T3-27/60(멀티턴) · T3-28(멀티쿼리) · T3-70(단계 툴) · T3-95(판단 모델 27B) · T3-101(멀티 다음 이어 묻기) · T3-102(표 계획) · T3-110(실서버 QA) · T3-112~115까지 반영했다.
> **더 깊이 볼 문서:** span·툴 인자·프롬프트 전문은 [pipeline-tracing-map.md](pipeline-tracing-map.md), 각 결정의 옵션 비교와 측정 수치는 `plans/T3-xx.md`.
> [react-agent-architecture.md](react-agent-architecture.md)는 T3-03 시점(표 계획 `plan` 노드가 생기기 전)의 문서다. 지금 구조는 이 문서를 기준으로 본다.

---

## 1. 한 줄 요약

LangGraph `StateGraph` 하나가 **정해진 단계**(이해 → 후보 검색 → 표 계획 → 표 선택 → 계산·답 → 차트 → 검수 → 마무리)를 지난다.
단계마다 **LLM(Qwen 27B)은 다음 행동 하나만 고르고**, 다음 노드는 그 값으로 **조건부 경로**가 정한다.
LLM 하나가 루프를 돌며 툴을 마음대로 부르는 구조(단일 ReAct 루프)가 아니다.

```
사용자 질문 ─▶ understand ─▶ candidates ─▶ plan ─▶ search ─▶ statistics ─▶ chart ─▶ review ─▶ finalize ─▶ 답
               (뭘 할까?)    (후보 표 찾기) (표 몇 개?) (표 고르기) (숫자·문장)   (차트)   (출처·검증)
```

## 2. 설계 원칙 다섯 가지

이 다섯 가지가 아래 모든 설계 결정의 이유다. 평가 기준 우선순위(데이터 정확성 > 예외 처리 > 질의 이해 > …)에서 나왔다.

| # | 원칙 | 왜 | 어떻게 지키나 |
|---|---|---|---|
| 1 | **숫자는 코드가 계산하고 LLM은 문장만 쓴다** | LLM이 만든 숫자는 버그다 (데이터 정확성 1순위) | 숫자는 실전 1 `compute`(pandas)와 `combine_values`만 만든다. 답 문장은 `{f번호}` 자리표시자로만 숫자를 넣고 `verify`가 검사 |
| 2 | **LLM은 고르기만 한다** | 판단은 LLM이 잘하지만, 표 키·숫자·새 낱말을 지어내면 추적이 안 된다 | 정해진 값 중 하나(Action), 후보 번호, 원문 낱말로만 다시 쓰기. 코드가 `grounded()`·`verify_reading`·`verify_split`으로 다시 검사 |
| 3 | **재시도는 최대 1회** | 지연·비용 상한을 고정하고, 루프에 빠지지 않게 | 재작성 재시도 1 · 검색 거절 뒤 재검색 1 · 표 불일치 뒤 재검색 1 |
| 4 | **LLM 장애 = 턴 실패가 아니다** | 판단 서버가 죽어도 서비스는 답해야 한다 | 판단은 모두 `react.safe`로 감싸 실패하면 규칙 경로(기본: 검색)로 간다 |
| 5 | **단계를 툴 밖에 숨기지 않는다** | 툴 호출(span)이 곧 채점·추적 근거다 | 판단 단계도 툴(`classify_question` 등)로 감싸고, 노드는 실전 1·2를 직접 부르지 않고 툴을 거친다 |

## 3. 왜 이 구조인가 (결정 기록 요약)

### 3-1. "단계별 ReAct 판단"을 고른 이유 (T3-03)

세 안을 비교했다.

| 안 | 구조 | 판정 |
|---|---|---|
| A | 지금 그래프 + 검색 앞 판단 + 검색 실패 시 재작성 1회 | 안전하지만 판단 범위가 좁음 |
| **B (채택)** | **단계마다 판단 노드**: 이해 → 재작성(+충분성 판단) → 검색 → 답 → 검수 | 사용자 흐름과 단계가 1:1, 단계마다 Thought가 남아 디버깅·발표에 쓰기 좋음, 툴 계약 유지 |
| C | LLM 하나가 Thought/Action 루프로 툴 8개 순서를 모두 정함 | 툴 순서가 매 턴 흔들려 정확도 하락 위험, LLM 호출 4~8회/턴으로 비용·지연 최대 |

B를 고른 핵심 이유는 **정확도와 예측 가능성**이다. 통계 질의는 흐름이 거의 정해져 있어서(찾고 → 계산하고 → 보여 준다) LLM이 순서를 정할 필요가 없다.
LLM이 필요한 곳은 "이 질문을 어떻게 이해할지", "표가 몇 개 필요할지" 같은 **판단 지점**뿐이다.

처음에는 "규칙이 판단 못 한 턴에만 Qwen"이었으나, 실측에서 개선이 없어 **매 턴 Qwen이 먼저 판단**하도록 바꿨다(2026-11-24).
단일 루프·Plan-and-Execute·멀티 에이전트의 정식 비교는 T3-10(ADR)에서 같은 평가셋으로 한다.

### 3-2. "질의 이해"와 "표 계획"을 나눈 이유 (T3-102)

예전에는 understand가 멀티쿼리 분해까지 정했다. 그런데 **표가 몇 개 필요한지는 질문 문장만 봐서는 모른다.**
"출생아 수와 사망자 수"는 한 표에 같이 있을 수도, 다른 표일 수도 있다. 그래서 경계를 이렇게 나눴다.

| 단계 | 정하는 것 | 보는 것 |
|---|---|---|
| `understand` | 되묻기 · 즉답 · 검색 · 이어 묻기 해석 (**멀티턴**) | 질문 + 직전 대화 |
| `plan` | 단일표 · 다중표 · 질의 분해 (**멀티쿼리**) | 질문 + **실제로 찾은 후보 표 상위 5개** |

즉 **멀티턴은 understand, 멀티쿼리는 plan**이 맡는다. 이 문서의 6장·7장이 각각에 해당한다.

## 4. 한 턴의 전체 흐름

```mermaid
flowchart TD
    Q([사용자 질문]) --> U

    U{"understand<br/>27B: 무엇을 할까?"}
    U -- "인사·통계 무관 / 되묻기" --> F
    U -- "다듬어야 검색 가능" --> RW
    U -- "새 질문 · 조건을 채워 다시 찾는 이어 묻기" --> C
    U -- "직전 표로 답할 이어 묻기" --> ST
    U -- "차트만 다시" --> CH
    U -- "직전 멀티 답을 잇는 이어 묻기" --> MU

    RW["rewrite<br/>27B: 검색용 한 문장 + 충분한가?"]
    RW -- 충분 --> C
    RW -- "2회 불충분" --> F

    C[["candidates<br/>retrieve_candidates<br/>(1차 검색·리랭크, LLM 없음)"]]
    C -- 새 질문 --> P
    C -- "이어 묻기 · 재검색" --> S

    P{"plan<br/>27B: 표가 몇 개 필요한가?"}
    P -- "single · multi_table" --> S
    P -- decompose --> MU

    S[["search<br/>search_tables<br/>(2차 리랭커·gate: 답할 수 있나)"]]
    S -- 답할 수 있음 --> ST
    S -- "맞는 표 없음 (1회)" --> RW
    S -- 거절 --> F

    ST[["statistics<br/>summarize_stat = 실전 1<br/>(숫자·답 문장)"]]
    ST -- 답함 --> CH
    ST -- "이어 묻기인데 직전 표에 조건 없음" --> C
    ST -- "거절·되묻기" --> F

    MU[["multi<br/>하위 질문마다 검색·계산<br/>+ combine_values"]]
    MU --> F

    CH[["chart<br/>make_chart (요청한 턴만)"]]
    CH --> R
    R["review<br/>review_answer<br/>(출처 줄·숫자 검증)"] --> F
    F(["finalize<br/>outcome 결정 · 다음 턴용 상태 저장"]) --> A([답 + 출처 + 차트])

    classDef llm fill:#fde68a,stroke:#b45309,color:#1f2937
    classDef tool fill:#bfdbfe,stroke:#1d4ed8,color:#1f2937
    classDef code fill:#e5e7eb,stroke:#4b5563,color:#1f2937
    class U,RW,P llm
    class C,S,ST,MU,CH tool
    class R,F code
```

범례: 노랑 = 27B가 판단하는 노드 · 파랑 = 결과를 가져오는 툴 노드 · 회색 = 코드만.

**경로별 요약**

| 이번 턴 | 지나는 노드 |
|---|---|
| 새 질문 (보통) | understand → candidates → plan → search → statistics → chart → review → finalize |
| 새 질문, 따로 답할 질문 둘 이상 | … → plan(decompose) → multi → finalize |
| 이어 묻기: 직전 표 그대로 | understand → statistics(직전 표) → chart → review → finalize |
| 이어 묻기: 조건을 채워 새로 찾음 | understand → candidates → search → … (plan 건너뜀) |
| 이어 묻기: 직전 답이 멀티 | understand → multi → finalize |
| 차트만 다시 | understand → chart → finalize |
| 인사·되묻기 | understand → finalize (코드 고정 문장) |

## 5. 누가 무엇을 정하나 (역할 분담)

| 주체 | 정하는 것 | 만들지 않는 것 |
|---|---|---|
| **Qwen 27B** (`STAGE2_MODEL`, 생각 끔) | 이번 턴 행동 · 이어 묻기 해석 · 재작성 문장과 충분성 · 표 계획(route, 후보 번호) · 애매한 질문 분해 · 2차 리랭크 | 숫자, 표 키(번호로만 고름), 원문에 없는 낱말·지역·연도 |
| **Qwen 8B** (`AGENT_MODEL`) | 화면의 핵심 수치 번호 고르기, 운영에서는 답 문장(T3-115 `STAT_PROVIDER=light`) | 숫자 (자리표시자만) |
| **실전 2** (`search_tables`·`retrieve_candidates`) | 후보 표 검색, 최종 표 선택, "답할 수 있는가" 검수(gate) | 답 |
| **실전 1** (`summarize_stat`) | 계산 계획 · pandas 계산 · 답 문장 · 차트 데이터 · 계획 검사(T3-112) | — |
| **코드 (규칙)** | 경로 분기, 상대 연도 계산, 지어낸 낱말 검사, 출처 줄, 재시도 상한, 지역 오타 확인 | — |

모든 LLM 출력은 **JSON 한 줄**로 받아 Pydantic으로 검증한다. tool calling·structured output은 쓰지 않는다(경량 Qwen 서버에서 확인 안 됨, HCX는 400 거절).

## 6. 멀티턴 설계

### 6-1. 턴 사이에 남는 상태

LangGraph checkpointer가 `thread_id`마다 아래 값을 다음 턴으로 넘긴다. 이번 턴에만 쓰는 값은 understand가 매 턴 비운다.
실전 1·2의 내부 상태는 저장하지 않는다(`runtime.without_checkpointer`).

| 상태 | 뜻 | 쓰이는 곳 |
|---|---|---|
| `active_table` | 직전에 답한 표 = 다음 턴의 "그 표" | 지시어·이월 턴에서 재사용 |
| `active_question` | 직전에 답한 **해석된** 질문 (조건이 채워진 문장) | 이월의 기준 문장 |
| `active_chart` | 직전 차트 데이터 | "막대그래프로 바꿔줘" |
| `active_multi` | 직전 답이 표가 다른 하위 질문들이었나 | 멀티 다음 이어 묻기 (T3-101) |
| `active_place` | 직전 답의 시도 | "거기는?"의 '거기' (T3-110) |
| `pending_clarify` · `region_clarify` | 되물은 원 질문, 지역 오타 되묻기 정보 | 되묻기 다음 턴 |
| `topic_questions` | 이번 주제 질문 최대 5개 | joint 판단 모드 입력 (T3-108) |

**거절된 턴은 표를 비운다.** 거절 뒤에 더 오래된 성공 턴의 표로 몰래 되돌아가지 않게 하기 위해서다. 질문 문장은 다음 턴 문맥으로 남긴다.

### 6-2. 이어 묻기를 이해하는 방식

understand 노드 안에서 `classify_question` 툴이 다음 순서로 판단한다.

1. **27B 행동 판단** (`Judge.understand`): `template | clarify | rewrite | search` 중 하나.
2. **코드 보정**: 지표 낱말이 있거나 풀어 쓴 질문인데 clarify를 골랐으면 search로 바꾼다(되묻기 남발 방지).
   대화 첫 턴인데 "작년 거랑 비교해줘"처럼 앞말을 가리키면 clarify로 바꾼다.
3. **27B 이어 묻기 해석** (`read_turn`, `INTERPRETER=llm`): 직전 질문 + 이번 질문 → 조건을 채운 독립 질문(`resolved_question`)과 "직전 표를 다시 쓸까".
4. **코드 검사**: 해석 문장의 낱말·숫자가 대화 안에 있는지(`verify_reading`), 직전 표에 그 시도가 있는지(`region_gap`). 상대 연도는 코드가 계산한다.

LLM이 먼저 읽고 코드가 검사하는 이유: 규칙만으로는 표현이 너무 다양해서 놓치는 경우가 많았고(T3-95), LLM만 믿으면 원문에 없는 조건을 지어낸다.

### 6-3. 이어 묻기 유형별 처리

| 유형 | 예 (직전 → 이번) | 처리 | 경로 |
|---|---|---|---|
| 지시어 | "2024년 출생아 수" → "그 표에서 부산은?" | 직전 표를 그대로 쓴다 | statistics |
| 조건 이월 | "2024년 서울 출생아 수" → "2020년은?" | "2020년 서울 출생아 수"로 다시 써서 직전 표에 묻는다 | statistics |
| 지표만 바뀜 | "2024년 출생아 수" → "이혼은?" | "2024년 이혼은?"으로 **새로 찾는다** (표가 바뀌므로) | candidates → search |
| 직전 표에 없는 시도 | 전국 표로 답함 → "서울은?" | 직전 표 대신 새로 찾는다 (실전 1이 전국 값을 읽는 오답 방지) | candidates → search |
| 직전 표로 답 못 함 | 이월했는데 실전 1이 "표에 그 조건 없음" | 해석 문장으로 **1회** 다시 찾는다 | statistics → candidates |
| '거기' | 직전 답이 부산 → "거기 혼인 건수는?" | 코드가 '거기'를 직전 답의 시도로 바꾼다. 시도가 하나로 정해지지 않으면 되묻는다 | 경우에 따라 |
| 차트만 | → "막대그래프로 보여줘" | 숫자는 그대로, `make_chart`로 다시 그림 | chart → finalize |
| 직전 답이 멀티 | "출생아 수와 사망자 수" → "2020년은?" | 직전 질문 **전체**로 해석해 다시 나눈다 (마지막 하위 질문만 잇던 버그 수정, T3-101) | multi |
| 상대 연도 | "작년", "전년", "그 2년 뒤" | 오늘 기준(작년·올해·N년 전)과 직전 질문 기준(전년·이듬해·그해)을 나눠 코드가 숫자 연도로 바꾼다. "작년 대비" 같은 비교 표현은 그대로 (T3-114) | — |

### 6-4. 되묻기 → 답 턴

되묻기는 **무엇을 세는지 전혀 알 수 없을 때만** 한다. 지역·기간이 없어도 지표가 분명하면 검색한다(없는 조건은 실전 1이 최신값·전국 등 기본값으로 답하고 그 사실을 밝힌다).

| 되묻기 종류 | 다음 턴 처리 |
|---|---|
| 일반 되묻기 ("어떤 통계를 찾으시나요?") | 원 질문 + 답을 합쳐 `rewrite`로 보낸다. 단, 이번 말이 혼자 뜻이 통하는 새 질문이면 합치지 않는다(T3-103) |
| 지역 오타 ("'붓산'은 부산광역시를 말씀하신 건가요?", T3-114) | "네" → 짐작한 이름, 지역 이름 답 → 그 이름으로 원 질문을 고쳐 다시 판단 |

**지역 오타를 코드가 고치지 않고 되묻는 이유:** 오타 형태는 끝이 없어 규칙으로 다 막을 수 없고, 잘못 고치면 엉뚱한 지역 값을 답한다.
27B가 오타로 봐도 코드가 확인(질문에 그 말이 있음 · 파서가 지역으로 못 읽음 · 짐작한 이름은 실제 지역)한 것만 되묻는다. 정상 지역을 오타로 몰아 되묻는 것을 막기 위해서다.

### 6-5. 예: 세 턴 대화

```mermaid
sequenceDiagram
    actor User as 사용자
    participant U as understand (27B)
    participant S as 검색 (실전 2)
    participant P1 as summarize_stat (실전 1)

    User->>U: "2024년 서울 출생아 수 알려줘"
    U->>S: 새 질문 → candidates → plan(single) → search
    S->>P1: 표 A
    P1-->>User: 답 + 출처 (active_table = A, active_question = 이 문장)

    User->>U: "2020년은?"
    Note over U: 이월 해석 → "2020년 서울 출생아 수"<br/>코드 검사 통과, 직전 표 재사용
    U->>P1: 표 A + 해석 문장 (검색 없음)
    P1-->>User: 답 + 출처

    User->>U: "사망자 수는?"
    Note over U: 지표만 바뀜 → "2020년 서울 사망자 수"<br/>표가 바뀌므로 새로 찾음
    U->>S: candidates → search (plan 건너뜀)
    S->>P1: 표 B
    P1-->>User: 답 + 출처 (active_table = B)
```

## 7. 멀티쿼리 설계

### 7-1. 표 계획: 세 가지 route

새 질문 검색 턴은 1차 검색 직후 `plan` 노드에서 `plan_tables` 툴이 **후보 표 상위 5개의 카드(이름·설명) + 질문**을 27B에 보여 주고 route를 정한다.

| route | 언제 | 예 | 처리 |
|---|---|---|---|
| `single` | 지표 하나, 또는 같은 지표를 지역·연도끼리 비교, 한 표에 다 있음 | "서울과 부산 출생아 수 비교" | 표 하나로 실전 1 |
| `multi_table` | 다른 표의 지표 둘 이상을 **함께 계산해 한 답** | "출생아 수 대비 사망자 수 비율" | 27B가 고른 표 2~3개를 실전 1 다중 표 경로에 한 번에 |
| `decompose` | **따로 답할** 질문 둘 이상 | "혼인 건수는 얼마고, 1인 가구는 몇 가구야?" | 하위 질문마다 따로 검색·계산 (`multi` 노드) |

- 27B는 표를 **후보 번호**로만 고른다. 번호가 후보 밖·중복이거나 2~3개가 아니면 코드가 `single`로 내린다.
- 애매하면 `single`이 기본이다. 가장 단순한 경로가 가장 덜 틀린다.
- 27B가 없거나 장애면 규칙 분해기가 나누면 decompose, 아니면 single.
- 이어 묻기 턴과 재검색 턴은 plan을 건너뛴다(이미 무엇을 찾을지 정해져 있음).

### 7-2. 질문 나누기 (분해기, `multiquery.py`)

decompose일 때 하위 질문 문장은 **LLM이 새로 쓰지 않고** 분해기가 원문을 자른다.

1. 강한 구분자(`?` 문장 끝, `,`, "그리고", "또")로 자른다. 질문이 아닌 조각("서울이랑 경기도 비교해줘")은 앞 조각에 다시 붙인다.
2. 약한 구분자("와·과·랑·하고·및")는 **잘린 조각의 지표가 서로 다를 때만** 자른다. "서울과 부산 조사망률"은 지표가 하나라 안 자른다.
3. 공통 조건(기간·시도·성별)은 원문에서 가져와 하위 질문마다 코드가 붙인다. "2024년 경기도 출생아 수와 외국인주민 수" → ["2024년 경기도 출생아 수", "2024년 경기도 외국인주민 수"]
4. "둘의 차이는?" 같은 끝말은 계산 연산(`diff | sum | ratio`)이 된다.
5. 규칙으로 판단이 애매하면 27B에 한 번 묻고, 결과는 코드가 검사한다(`verify_split`). 통과 못 하면 나누지 않는다.

### 7-3. multi 노드 동작

```mermaid
flowchart LR
    SQ["하위 질문 N개"] --> SR["하위 질문마다<br/>retrieve_candidates → search_tables"]
    SR --> SAME{"모두 같은 표?"}
    SAME -- 예 --> ONE["나누지 않은 것으로 보고<br/>원문 한 번으로 summarize_stat"]
    SAME -- 아니오 --> EACH["하위 질문마다 summarize_stat<br/>+ review_answer"]
    EACH --> OP{"계산 연산이 있고<br/>둘 다 답함?"}
    OP -- 예 --> CV["combine_values<br/>(코드가 차이·합·비율 계산)"]
    OP -- 아니오 --> JOIN["하위 답을 순서대로 이어 붙임"]
    CV --> JOIN
```

- **같은 표 되돌림:** 나눴는데 모두 같은 표를 찾으면 과분해로 보고 원문 한 번으로 묻는다.
- **부분 답:** 하위 질문 하나가 거절되면 나머지는 답하고, 그 하위 질문에는 거절 문장을 붙인다. 지어내지 않는다.
- **하위 답도 검수:** 하위 답마다 `review_answer`가 출처 줄·숫자 검증을 한다(단일 턴과 같은 기준).
- **표끼리 계산:** 표가 다른 두 값의 차이·합·비율은 `combine_values`가 코드로 계산한다. LLM은 숫자를 만들지 않는다.
- **다음 턴:** "그 표"는 마지막으로 답한 하위 질문의 표, 직전 질문은 이번 턴 질문 **전체**, `active_multi=True`(6-3 "직전 답이 멀티" 참고).
- 멀티 답에는 차트를 그리지 않는다(하위 답마다 차트가 필요해지면 추가).

### 7-4. 다중 표를 실전 1에 함께 넘기는 우선순위

statistics 노드가 첫 시도에서 표 2~3개를 함께 넘기는 출처는 이 순서다. 함께 묻기가 답하지 못하면(계산 거절 제외) **첫 표 하나로 다시** 묻는다. 한 표 경로보다 나빠지지 않게 하기 위해서다.

1. `plan_keys` — plan이 `multi_table`로 고른 표 (T3-102)
2. `together` — 2차 리랭커가 "함께 읽어야 한다"고 낸 표 (T3-61)
3. `operand_keys` — 지표별 검색으로 고른 표 (T3-100, `AGENT_COMPOSITE` 켰을 때만)

## 8. 툴 설계

### 8-1. 툴 계약

- 모든 툴은 `@tool(response_format="content_and_artifact")`이다.
  - **content** = 채점기와 추적(span)이 읽는 JSON. 계약(Pydantic)이 고정돼 있다.
  - **artifact** = 노드만 쓰는 파이썬 객체(검색 상태, 차트 스펙 등).
- 노드는 `call_tool()`로 툴을 부르고, 실전 1·2를 직접 부르지 않는다. 그래서 **툴 span이 곧 에이전트가 한 일의 기록**이다.
- 툴 설명(docstring)은 LLM에게도 보이므로 한국어로 쓴다.
- 판단 단계도 툴로 감싼 이유(T3-70): 단계를 툴 밖에 숨기면 "무엇을 판단했는지"가 추적·채점에 남지 않는다.

### 8-2. 툴 목록

| 툴 | 부르는 노드 | 하는 일 | LLM | 부류 |
|---|---|---|---|---|
| `classify_question` | understand | 이번 턴 행동 + 이어 묻기 해석 + 직전 멀티 재분해 | 27B | 단계 |
| `rewrite_question` | rewrite | 검색용 한 문장 + 충분성 판단 | 27B ×2 | 단계 |
| `retrieve_candidates` | understand(미리 검색) · candidates · multi | 실전 2 검색 앞부분(파싱 → 임베딩 → dense·BM25 → 융합 → 1차 리랭크) | 없음 | 단계 |
| `rewrite_queries` | candidates | 검색용 문장(지표별 문장 포함) | 27B | 단계 (기본 꺼짐) |
| `plan_tables` | plan | single · multi_table · decompose | 27B (+분해기) | 단계 |
| `search_tables` | search · multi | 실전 2 검색 뒷부분(2차 리랭크 → gate) = 표 선택 + "답할 수 있나" | 27B (리랭커) | 선택 |
| `summarize_stat` | statistics · multi | 실전 1: 계산 계획 → pandas 계산 → 답 문장 → 차트 데이터 | 실전 1 내부 | **결과** |
| `make_chart` | chart | 요청한 종류로 차트 다시 그리기 | 없음 | **결과** |
| `combine_values` | multi | 표가 다른 두 답의 차이·합·비율 | 없음 | **결과** |
| `review_answer` | review · multi | 출처 줄 붙이기, 검증 못 한 숫자·빠진 연도 안내 | 없음 | 단계 |
| `pick_key_fact` | review | 화면에 크게 보일 핵심 수치 번호 | 8B | 단계 |

**검색을 두 툴로 나눈 이유 (T3-60):** 앞부분(`retrieve_candidates`)은 LLM이 없어 빠르다. 그래서 understand가 27B 판단을 기다리는 동안 **원문으로 미리 돌려 둔다**(`AGENT_PREFETCH`, 기본 켬).
판단이 "새 질문 검색"이면 그 결과를 그대로 쓰고, 다른 경로로 가면 버린다. 뒷부분(`search_tables`)은 plan을 거친 뒤 돈다.

### 8-3. 채점과 툴 부류

| 부류 | 툴 | 골든에 없는데 부르면 |
|---|---|---|
| 단계·선택 (정보를 모으거나 판단만) | `classify_question` · `rewrite_question` · `retrieve_candidates` · `rewrite_queries` · `plan_tables` · `review_answer` · `pick_key_fact` · `search_tables` | 감점 없음 |
| **결과** (사용자에게 숫자·문장·차트가 나감) | `summarize_stat` · `make_chart` · `combine_values` | `extra_call` 감점 (예: 거절할 턴에 차트를 그림) |

판단 단계를 툴로 드러내도 감점되지 않게 한 규칙이다. 감점은 "사용자에게 잘못된 결과가 나갔는가"로만 한다.

## 9. 안전장치와 실패 처리

| 상황 | 처리 |
|---|---|
| 27B 장애·형식 오류 | 그 판단만 버리고 규칙 경로. understand 실패면 검색으로 간다 |
| 재작성 문장에 원문에 없는 숫자·지역 | 버리고 원문 사용 (`grounded()`) |
| 재작성 2번 모두 불충분 | 되묻기로 끝 |
| 검색 거절, 이유가 "맞는 표 없음"(`no_item`) | 거절 이유를 재작성 입력으로 **1회** 재검색. 재작성이 원문과 같으면 같은 검색을 다시 돌지 않고 거절 |
| 검색 거절, 범위 밖 등 | 바로 거절 문장. 툴을 더 부르지 않는다 |
| 이어 묻기인데 직전 표에 조건 없음 | 해석 문장으로 **1회** 새로 찾음 |
| 실전 1 계산 거절(표로 할 수 없는 계산) | 다른 표·재검색으로 풀리지 않으므로 바로 끝 |
| 실전 1 계산 계획이 의심스러움 | 계산 뒤 LLM 검사기가 보고 불통과면 LLM 계획 1회, 그래도 불통과면 "검사 불일치" 안내를 붙임 (T3-112, `STAT_PLAN_CHECK`) |
| 답에 출처 줄 없음 | review가 코드로 붙인다 (`KOSIS / 조사명 / 통계표명`) |
| 다른 후보 표로 재시도 | 기본 끔 (`ALT_TABLE_BUDGET=0`). 틀린 표로 답한 사례가 있었다 (T3-23) |

## 10. 설정 스위치

| 변수 | 값 | 기본 | 설명 |
|---|---|---|---|
| `AGENT_STEPS` | `off` · `a` · `b` | `b` | off = 27B 판단 없음(매 턴 검색), a = 이해 + 거절 뒤 재작성, b = a + 충분성 판단 + 표 계획 |
| `INTERPRETER` | `llm` · `hybrid` · `rules` | `llm` | 이어 묻기 해석: 27B가 먼저 읽고 코드 검사 |
| `AGENT_UNDERSTAND` | `split` · `joint` | `split` | joint = 이번 주제 질문 묶음을 보고 행동·해석을 27B 한 번에 (T3-108) |
| `AGENT_PREFETCH` | on · off | 켬 | understand 판단 중 후보 검색 미리 돌리기 |
| `AGENT_REWRITE` | `off` · `search`(`both`) | `off` | 검색용 문장 재작성 (T3-72/113) |
| `AGENT_MULTI_SEARCH` · `AGENT_COMPOSITE` | on · off | 끔 | 지표별 검색 · 복합표 경로 (T3-73/100) |
| `ALT_TABLE_BUDGET` | 정수 | `0` | 표 불일치 때 다음 후보 표 재시도 수 |
| `STAT_PROVIDER` | `hcx` · `light` · … | `hcx` | 실전 1 답 문장 모델. 운영은 `light`(8B)로 전환 (T3-115) |
| `STAT_PLAN_CHECK` | `off` · `shadow` · `on` | `off` | 실전 1 계산 결과 LLM 검사기 (T3-112) |
| `STAGE2_MODEL` · `STAGE2_BASE_URL` | — | — | 판단·리랭크·해석·분해에 쓰는 27B |
| `AGENT_MODEL` · `AGENT_BASE_URL` | — | — | 8B (핵심 수치, light 답 문장) |

설정은 셸 환경 → [backend/app/config.py](../backend/app/config.py) → [backend/app/main.py](../backend/app/main.py) `build_agent()` → `build_graph()`로 넘어간다. 실전 1·2는 환경변수를 직접 읽지 않는다.

## 11. 측정 현황과 남은 일

| 항목 | 상태 |
|---|---|
| 멀티턴 대화 성공률 (오프라인, T3-27) | 0.340 → 0.915 |
| 단계별 ReAct 구조 변경 회귀 (오프라인, T3-03) | 대화 성공률·툴 정확도 전·후 동일 (회귀 없음) |
| 표 계획 `plan` (T3-102) | 구현·오프라인 통과. 복합표 H041–H070 + 회귀 묶음 e2e 측정 전 |
| T3-112~115 (계산 검사기·재작성·상대 연도·오타 되묻기·답 문장 8B) | 구현·오프라인 통과. 서버 측정 전 |
| 아키텍처 3종 비교 (단일 ReAct · Plan-and-Execute · 멀티 에이전트, T3-10) | 미착수. ADR로 결정 예정 |

실측은 공유 GPU 서버를 쓰므로 돌리기 전에 팀에 알린다. 전→후 비교는 `python -m evals.compare` 판정을 따른다([evals/README.md](../evals/README.md) 11장).

## 12. 코드 지도

| 파일 | 내용 |
|---|---|
| [graph/main_graph.py](../src/kosis_agent/graph/main_graph.py) | 노드·조건부 경로 조립 (`build_graph`). 흐름을 볼 때 여기서 시작 |
| [graph/step_tools.py](../src/kosis_agent/graph/step_tools.py) | 단계 툴: `classify`(이해·이어 묻기) · `plan`(표 계획) · `rewrite` · `review` · 지역 오타 되묻기 |
| [graph/react.py](../src/kosis_agent/graph/react.py) | 27B 판단(`Judge`), 출력 계약(`UnderstandStep`·`PlanStep` 등), `grounded`, 고정 문장 |
| [graph/context.py](../src/kosis_agent/graph/context.py) | 이어 묻기 해석 `read_turn`, `verify_reading`, 상대 연도 계산 |
| [graph/followup.py](../src/kosis_agent/graph/followup.py) | 후속 질문 규칙(지표만 바뀜·시도 더하기·`region_gap`), '거기' 처리 |
| [graph/multiquery.py](../src/kosis_agent/graph/multiquery.py) | 질문 분해기 `split_question`, `verify_split` |
| [graph/state.py](../src/kosis_agent/graph/state.py) | `AgentState`, `ChatResult`, checkpointer, 주제 기억 |
| [graph/coverage.py](../src/kosis_agent/graph/coverage.py) · [graph/answer_checks.py](../src/kosis_agent/graph/answer_checks.py) | 다중 표 답이 연도·표를 다 덮었는지, 답 직후 지역·계산 검사 |
| [retrieval/search.py](../src/kosis_agent/retrieval/search.py) · [retrieval/search_steps.py](../src/kosis_agent/retrieval/search_steps.py) | `retrieve_candidates`·`search_tables` 툴, 미리 검색 보관 |
| [services/statistics.py](../src/kosis_agent/services/statistics.py) · [services/chart.py](../src/kosis_agent/services/chart.py) · [services/combine.py](../src/kosis_agent/services/combine.py) | `summarize_stat` · `make_chart` · `combine_values` 툴 |
| [observability/tracing.py](../src/kosis_agent/observability/tracing.py) | 노드·툴·LLM span 기록 (서비스·평가 공용) |
| `tests/test_react.py` · `tests/test_plan.py` · `tests/test_workflow.py` · `tests/test_t3114.py` | 판단·표 계획·흐름·오타 되묻기 오프라인 테스트 (가짜 판단 모델 사용) |
