# 질의 이해에 직전 턴 문맥이 들어가는가 (2026-12-04, 읽기 전용 조사)

사용자 지적(12/4 03:29 UTC): 질의 이해가 원본 쿼리 하나만 보고 되묻기·검색·이어묻기를 판단한다. 그래서 전 질문 내용을 모른 채 이어묻기를 판단한다. 전 질문이 있으면 같이 입력해야 한다.

## 1. 지금 understand에 들어가는 입력 (main, 이 PC 작업 트리 기준)

| 판단 | 위치 | 입력 |
|---|---|---|
| understand 노드 | `src/kosis_agent/graph/main_graph.py`:261–286 | 이번 질문 + `previous_question=state.active_question` + `previous_table=state.active_table` + `pending_question=state.pending_clarify` + `previous_multi` |
| 1단계: 행동 고르기 (Qwen 27B) | `graph/react.py` `Judge.understand`:210–232 | `human = "직전 질문: {previous}\n이번 질문: {question}"`. 직전 질문은 들어간다. 직전 답·표 이름·결과(answered/refused)는 안 들어간다. |
| 되묻기 다음 턴 | `graph/step_tools.py` `classify`:70–76 | 규칙만 쓴다(`new_question_after_clarify`). 되묻은 질문 + 이번 답을 합칠지 정하고, LLM은 쓰지 않는다. |
| 2단계: 이어묻기 해석 (27B, `INTERPRETER=llm`) | `graph/context.py` `read_turn`:340–380, 프롬프트 `make_llm_reader`:313–326 | 직전 질문 + 이번 질문 → use_previous_table · standalone_question(조건을 채운 문장) · chart_only. 코드가 `verify_reading`으로 검사한다. |
| 직전 표에 없는 시도 | `step_tools.classify`:103–105 `region_gap` | 해석 문장 + 직전 표 키 → 그 표에 없는 시도면 새로 찾는다. |
| 재작성 (T3-72) | `main_graph.py`:236–248 `rewrite_queries` | 이어묻기로 판단된 턴(carried·reused·resolved≠원문)에만 `previous_question`을 넘긴다. |

상태 저장(`graph/state.py`:37–42, finalize `main_graph.py`:593–635)
- answered: `active_question = resolved_question`(합친 문장), `active_table`, `active_chart`
- 검색 거절·표 없음: `active_question`은 남기고 표·차트는 비운다(#111, "거절된 질문을 다음 이어 묻기 문맥으로").
- **clarify·template로 끝난 턴: `active_question`을 바꾸지 않는다.** 되묻기는 `pending_clarify`만 남긴다.
- 대화 상태는 `thread_id`별 checkpointer에 있다(`backend/app/main.py`:347). 프론트가 같은 thread_id를 보내야 이어진다.

정리하면 "원본 쿼리 하나만 본다"는 그대로는 맞지 않다. 1단계(Qwen understand)와 2단계(read_turn) 모두 직전 질문 문장을 받는다. 배포 이미지(1c58899)도 같다(`react.py`:131).

빠진 것은 세 가지다.
- (a) 직전 질문 말고는 모른다. 직전 답(숫자·표 이름·결과)과 그 전 턴들을 모른다.
- (b) 1단계 출력에는 "이어묻기인가"가 없다. search/clarify/template/rewrite만 고르고, 이어묻기는 2단계가 따로 판단한다. 두 판단이 서로 결과를 보지 않는다.
- (c) 직전 질문이 비거나 오래된 경우가 있다. 아래 2장.

## 2. 이 구조에서 생길 수 있는 실패 꼴
1. **되묻기·즉답 뒤의 이어묻기**
   - 순서: 턴1 "2024년 서울 인구" → 답, 턴2 "통계 좀" → 되묻기, 턴3 "부산은?"
   - 턴3의 직전 질문은 턴1(active_question)이다. 되묻기 다음 턴이라 규칙(`new_question_after_clarify`)이 먼저 본다.
   - 그래서 "통계 좀 / 부산은?"이 합쳐지는지, 턴1을 잇는지가 규칙에만 달려 있다. 이 경로는 LLM이 문맥을 보지 않는다.
2. **짧은 이어묻기의 1단계 오판**
   - 직전 질문은 들어가지만, 프롬프트 예시가 "부산은?", "작년은?"처럼 단순하다.
   - 직전이 거절·표 없음이었거나 다중(multi) 답이었으면, "그럼 비율은?", "남자만"처럼 지표가 없는 말이 clarify(지표 없음)로 갈 수 있다.
   - clarify면 2단계(read_turn)까지 가지 않는다. `classify`:94–95에서 바로 끝난다.
3. **직전 답을 가리키는 말**
   - 예: "그 중 가장 많은 곳은?", "그 숫자의 2배는?"
   - 직전 질문 문장만 있고 직전 답(어떤 지역·값이 나왔는지)과 표 이름은 모른다.
   - 그래서 1단계가 search로 보내도 2단계가 조건을 채우지 못하고, 원문으로 새로 검색한다.

## 3. 수정 방향
- **A. 1단계 입력 보강 (작음)**
  - `Judge.understand`의 human에 직전 턴 묶음을 넣는다: 직전 질문(합친 문장), 직전 결과(answered/refused/clarify), 직전 표 이름(표 키 → 표명), 직전 답 핵심 한 줄(key fact 문장, 숫자 그대로).
  - 프롬프트에 "직전 턴을 이어 묻는 말이면 지표가 없어도 search"를 명시한다.
  - 되묻기·즉답 턴에도 `active_question`을 갱신하지 않고 남겨 두는 지금 동작은 유지한다. 대신 "직전 턴 = 되묻기"를 입력에 적는다.
  - 영향: understand 프롬프트 1곳. 숫자는 LLM이 만들지 않고 보기만 한다.
- **B. 1단계와 2단계를 한 번에 판단 (중간)**
  - understand 출력(UnderstandStep)에 `follow_up: bool`과 standalone 문장을 넣는다. 직전 턴 묶음(A의 입력)을 보고 행동과 이어묻기 해석을 한 번에 정한다. 코드 검사(`verify_reading`·`region_gap`)는 그대로 둔다.
  - LLM 호출이 1회 줄고, 두 판단이 어긋나는 일(1이 clarify → 2를 안 탐)이 없어진다.
  - 영향: `react.py`, `step_tools.classify`, `context.read_turn`의 llm 경로, 테스트(test_followup·test_workflow).
- **C. 되묻기 다음 턴도 LLM이 문맥으로 판단 (작음, A와 함께)**
  - `pending_question`이 있을 때 규칙 대신, 또는 규칙 다음에 27B가 판단한다. 입력은 되묻은 질문 + 그 전 답한 질문 + 이번 말이고, 합칠지·새 질문인지·이전 질문을 이을지를 정한다.

권하는 순서
1. A + C를 먼저 한다(프롬프트·입력만 바꿈, 스위치 `AGENT_UNDERSTAND_CONTEXT=off|on`).
2. 그래도 1·2단계가 어긋나는 실패가 남으면 B를 한다.

## 4. 측정
- 멀티턴 셋
  - e2e_golden(120)은 전부 1턴이라 이 문제를 재지 못한다.
  - 멀티턴 dev 시나리오는 `python -m evals.builders.multiturn`으로 만든다(`agent_scenarios_multiturn_dev*.jsonl`, `--layer agent`, evals/README.md §6). 테스트는 `tests/test_evals_multiturn.py`, `tests/test_followup.py`다.
- 추가 필요: 위 실패 꼴 3종(되묻기·즉답 뒤 이어묻기, 지표 없는 짧은 이어묻기, 직전 답 가리키기)으로 시나리오 10~20개를 만든다. 사용자 피드백 로그에서 실제 사례를 뽑으면 가장 좋다.
- 지표
  - 멀티턴 턴 통과율
  - understand action 정답률(search/clarify)
  - 이어묻기 판정(use_previous_table) 정확도
  - LLM 호출 수·지연
- 같은 날 off/on으로 돌리고 evals.compare로 판정한다. 1턴 e2e 회귀 묶음(30문항)으로 단일 질문 회귀도 확인한다.

## 5. 사용자 확인 필요
- 피드백 결과에 실제 사례(대화 thread)가 있으면 2장의 어느 꼴인지 맞춰 보려 한다. 특히 직전 질문이 비어 있었는지(thread_id가 이어졌는지)를 함께 확인해야 한다.
  - "전 질문을 모른 채"가 thread가 끊겨 `active_question`이 비어서 생긴 것이라면, 원인은 프롬프트가 아니라 thread_id 전달이다.
