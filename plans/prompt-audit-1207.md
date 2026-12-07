# LLM 판단 프롬프트 전수 점검 (12/7)

범위: 종합(kosis-t3113, T3-113 반영본), 실전 1(kosis-p1-t3112, T3-112 반영본), 실전 2(pin bf56bae). 읽기만 함, .env 미열람(서버 스위치 값은 확인 못 함).
방법: 세 묶음을 독립 리뷰어 3명이 나눠 읽고, 영향 큰 항목은 코드에서 다시 확인함(✔ = 직접 확인).

## 프롬프트 지도 (기본 켜짐 기준)

| 단계 | 위치 | 모델 |
|---|---|---|
| 공통 시스템 문장 role() | 종합 react.py:303 | 27B(+8B key_fact) |
| understand (template/clarify/rewrite/search) | react.py:132 UNDERSTAND_TASK | 27B |
| joint understand (T3-108) | react.py:148 JOINT_TASK | 27B, AGENT_UNDERSTAND=joint |
| 이어 묻기 해석 | context.py:315 make_llm_reader | 27B, INTERPRETER=llm |
| rewrite + sufficiency | react.py:339, 409 | 27B (AGENT_REWRITE=off일 때) |
| 검색 문장 rewrite_queries (+PARTS) | react.py:345, 250 | 27B, AGENT_REWRITE≠off |
| 표 계획 plan | react.py:413 | 27B |
| 분해기 | multiquery.py:258 | 27B |
| 핵심 수치 key_fact | react.py:430 | 8B |
| 2차 리랭커 | 실전 2 rerank/prompts/stage2-hcx-v6m.md (종합 기본 v6m) | 27B |
| 표 말 재작성·슬롯 | 실전 1 analyze-rewrite-v1 / slots-v1 | 27B |
| 계획 작성 | analyze-plan-v1(+examples, retry), plan-multi-v1, fill-v2, pick-v1, event-lookup-v1 | 27B |
| 검사기(T3-112) | plan_check.py SYSTEM_PROMPT | 27B |
| 답 문장 | compose-v2 (+example, retry) | 27B |
| (fallback) legacy 챗봇 | 실전 1 graph/legacy | STAT_FALLBACK=chatbot(기본)일 때 LLM이 숫자를 직접 씀 |

## 우선순위 높음

1. ✔ **2차 리랭커가 원문이 아니라 검색용 재작성 문장을 본다** (종합 main_graph.py:374 → search_question → search_tables).
   T3-113으로 검사에 걸린(year·region) 문장도 리랭커까지 간다. 주석 2곳(main_graph.py:379, queries.part_broken)은 "원래 질문으로 고른다"고 적혀 있어 코드와 다르다.
   v6m 프롬프트에는 입력이 낱말 나열일 수 있다는 안내도 없다(v5m에는 있었음).
   → 선택지: 리랭커·gate에는 resolved_question을 주고 재작성 문장은 1차 후보 찾기에만 쓰기 / 걸린 문장만 리랭커에서 원문으로.
2. ✔ **"작년"의 기준이 세 곳에서 다르다.**
   - 종합 context.absolute_year(139): 이어 묻기면 **직전 질문 연도 −1**, 새 주제여도 적용됨.
   - rewrite_queries 프롬프트: **오늘 −1**. 이어 묻는 턴엔 원문+직전 질문을 받으므로 검색은 2025년, 실전 1은 resolved_question(직전 기준)으로 서로 다른 연도.
   - 실전 1: STAT_TODAY(평가 고정 날짜)·표 최신. 종합 프롬프트는 date.today().
   - 비교 표현 제외 목록도 다르다: context는 "대비·보다"만, queries는 "에 비해·과 비교"까지.
   → 한 규칙(이어 묻기 = 직전 연도 기준인지 오늘 기준인지)을 정해 세 곳을 맞춰야 함.
3. ✔ **오타 지역 정책이 서로 반대.** role()(react.py:308) "오타나 없는 말로 보지 마라" vs rewrite_queries(374) "지역 이름은 그대로 둔다. 오타는 고친다" — 같은 시스템 메시지 안.
   해석기·joint는 "다른 낱말로 바꾸지 말라" → 고치면 verify_reading이 버리고 직전 지역으로 답함, 안 고치면 오타 문장으로 진행.
   rewrite_queries가 고쳐도 검색 문장에만 들어가고, 직전 표 재사용 턴에서는 아예 불리지 않음. 실전 1 재작성(T3-112)만 마지막 기회.
4. **이월 표시 없는 이어 묻기를 예시가 new로 몰아감**: 해석기·JOINT 예시 "인천 외국인 주민 수는?" → new(연도 이월 없음). "자기 지역이 있으면 새 질문"으로 학습될 수 있음. "그럼 그 지역에서 ~는?" 예시는 프롬프트에 없음(코드 PLACE_REF만).
5. **실전 1 검사기(T3-112)가 근접 이름 오매칭을 통과시킴**: plan_check "가장 가까운 이름을 읽은 것은 문제가 아님" — 주요 오답 유형(남자→남편, 20대→20-24세)이 바로 이것이고, pick 프롬프트 규칙 1("더 넓은/좁은 것은 고르지 않음")과 반대. → "질문의 범위보다 넓거나 좁은 칸이면 cell/condition"으로 바꾸는 안.
6. ✔ **검사기가 버려진 재작성 문장을 본다**: adapters.py:370 `said = sentence`가 lost로 버려진 재작성도 "[표의 말로 다시 쓴 질문]"으로 검사기에 보임(제가 넣은 부분, 고칠 대상).
7. **table_rewrite "always"의 lost 검사가 pick(최대/최소)·계산 fn(배수↔차이)을 보지 않음**: 재작성 프롬프트의 계산 말 목록에 "몇 배·가장 적은·N명당"이 없어 "순위/비율"로 뭉개질 수 있음. always는 규칙이 잘 읽은 질문에도 돌아 위험이 넓어짐.
8. **2차 리랭커 v6m에서 동점 규칙이 빠짐**: v4m/v5m의 "시점 없으면 최근까지 수록된 표, 지역 없으면 전국 있는 표, 질문에 없는 분류 적은 표"가 v6m엔 없음. 코드 순위는 개수 같으면 1차 순서.

## 중간

9. 표에 없는 조건은 코드를 안 적고 → 합계로 조용히 채움(실전 1 write HINTS_HEAD + plan 규칙 2). "없으면 없다고" 원칙과 충돌.
10. 검사기 입력: 규칙 경로의 [계획]은 셀 참조뿐이라 쓸모 적음, 주/보조 사실 구분 없음, FACTS_SHOWN=40에서 순위 결과가 잘릴 수 있음, 오늘 날짜 없음(작년 판단 불가).
11. 재계획 힌트가 HINTS_HEAD "[규칙이 읽지 못한 조건]" 밑에 들어가 조건 낱말로 읽힘, 실패한 계획을 보여 주지 않음, 긴 분류 메뉴에 필요한 코드가 없을 수 있음.
12. 한 턴에 같은 판단 반복: split에서 understand + 해석기, rewrite_queries가 이어 묻기를 세 번째로 해석. 지표 수를 plan·PARTS·분해기가 따로 판단.
13. joint: 검사가 허용하는 출처(직전+최근 2개)보다 프롬프트가 넓게 보여 줌(5개), UNDERSTAND 예시(키 4개)가 JOINT 예시 앞에 와 relation 누락 → new로 둔갑.
14. 예시가 골든과 겹침: understand "2010년 경상남도 동남아 출신 결혼이민자 수"(실제 실행에서 thought를 그대로 베낀 기록 있음), 실전 1 rewrite·slots "2030년 3명 이상 가구 비율 남자 여자"(H026), multi 예 2(자연증가), 실전 2 v4m 이전 예시들. v6m 예시는 가상 표라 괜찮음.
15. 실전 1 compose 숫자 검사는 아라비아 숫자만 봄("두 배", "절반"은 통과). 지역 간 차이에도 "(증가)/(감소)"를 붙여 "늘었습니다"로 쓰게 유도.
16. 실전 1 plan-v1 fn 목록에 per·cagr 없음(코드는 지원), plan-multi present에 extreme 없음(코드 오류 문구엔 있음), 예시 2는 dims 없는 select라 v3/v4 검사에 걸림.

## 낮음 (정리)

- 낡은 문구: react.py:9 "Action Input은 원문 숫자만", react.py:146 "JOINT 예시는 LLM_EXAMPLES와 같은 표현을 쓰지 않는다"(실제 5개 같음), context.py "HCX", 실전 2 rerank/hcx.py:8 "v3", rewrite_queries thought의 "지표 사이의 연산을 적는다"(calc_query 제거 후 쓰는 곳 없음).
- 형식 오류가 기본값으로 둔갑(relation→new, kind 목록 밖→검사 통과) — trace에서 구분 안 됨.
- 실전 2 v6m: fit=[]이고 reason이 목록 밖이면 거절 사유 없이 거절. 예시 카드(한 줄, 10개)와 실제 카드(여러 줄, 20개) 형식이 다름.
- 종합 services/openai_stat.py:60 choices가 비면 IndexError(연산자 우선순위).
- STAT_FALLBACK 기본 chatbot: 서버가 refuse인지 확인 필요(LLM이 숫자를 직접 쓰는 경로).

## 확인 결과 문제없음

- 실전 1 compose {f번호} 계약·재시도, 표 말 재작성의 "작년 그대로·새 숫자 금지"는 코드 검사와 일치.
- 실전 2 hq-v1(색인 빌드), v6m의 순위 세기를 코드로 옮긴 구조.
- 실전 1 리뷰어가 "종합 config가 plan_shape를 넘겨 깨진다"고 했으나 원래 폴더 기준이고, kosis-t3112 브랜치에서 이미 고침.
