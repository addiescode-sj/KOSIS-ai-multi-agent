<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

## 디자인 명세

화면·컴포넌트를 만들거나 고치기 전에 [DESIGN.md](DESIGN.md)를 읽고 그대로 따른다(Light Glow 색 토큰, 글자·모서리·간격 단계, `.lit` 빛 인터랙션, 컴포넌트 레시피, 체크리스트).
PR 전에 레포 루트에서 `python scripts/ui_tokens_check.py --fail`을 통과시킨다.

## 상태는 어디에 두는가 (PR #46 리뷰)

| 종류 | 위치 | 예 |
|---|---|---|
| 서버 상태 | TanStack Query 캐시 하나(`lib/query/client.ts`). 키는 `lib/query/keys.ts`에만 둔다 | `/auth/me`, 회원 대화 목록·한 대화 |
| 이 브라우저에만 있는 값 | 외부 store + `useSyncExternalStore` | 비회원 대화(`lib/chat/conversations.ts`), 알림 스위치(`lib/account/settings.ts`) |
| 화면 하나의 값 | 컴포넌트 `useState` | 입력값, 열린 Dialog |

- 로그인처럼 서버에서 알 수 있는 값은 서버 컴포넌트가 미리 읽는다. `prefetchQuery`를 await하지 않고 `HydrationBoundary`로 넘기며, 대기 중인 쿼리도 dehydrate한다.
  - 클라이언트는 `useSuspenseQuery`로 읽는다.
  - 미리 읽는 곳은 두 군데다: 루트 layout의 `AuthHydration`, `/chat/[id]`의 `SavedChatHydration`.
- `useSuspenseQuery`로 읽는 쿼리는 서버에서 미리 읽어 둔다. 그렇지 않으면 서버 렌더 중에 상대 주소 fetch가 실패한다.
- 쿼리 함수는 throw하지 않고 상태 값을 돌려준다. 예: `authFrom`, `chatFrom`. "없음"·"오류"는 error boundary가 아니라 화면 하나로 보여 준다.
- 잠깐 보이는 알림은 타이머로 지우지 않는다. mutation 상태에서 정하고, 다음 입력 때 `reset()`으로 지운다.

## 라우트 세그먼트: 로딩·에러 경계

로딩과 에러는 컴포넌트마다 따로 그리지 않고 경계(boundary)에서 한 가지 모양으로 보여 준다.

- `app/` 아래 `page.tsx`가 있는 폴더(세그먼트)마다 `loading.tsx`와 `error.tsx`를 같이 만든다. 둘 다 공용 컴포넌트를 다시 내보내기만 한다.
  - `loading.tsx`: `export { RouteLoading as default } from "@/components/route-loading";`
  - `error.tsx`: `"use client";` + `export { RouteError as default } from "@/components/route-error";`
  - `loading.tsx`는 같은 폴더의 `page.tsx`를, `error.tsx`는 `loading.tsx`와 `page.tsx`를 감싼다(같은 폴더의 `layout.tsx`는 감싸지 않는다. `node_modules/next/dist/docs/01-app/03-api-reference/03-file-conventions/loading.md`·`error.md`).
- 로딩은 가장 가까운 Suspense 경계의 fallback이 보여 준다. fallback 없는 `<Suspense>`는 두지 않는다(로딩 중 빈 화면).
  - 세그먼트 전체·페이지 단위(페이지 전환): `<Suspense fallback={<RouteLoading />}>`. 셸 없이 화면 가운데에서 은은한 브랜드색 빛이 퍼진다(`.route-glow`). 150ms 뒤에야 나타나서 빠른 전환에는 보이지 않는다.
  - 화면 안 일부(목록·검색 결과 등): 그 자리에 `<DotLoader label="…" />`. 셸(AppShell·AdminShell) 안에서 본문 영역 가운데에 놓인다.
- 서버 상태를 `useQuery`로 읽으면 `isPending` 분기에서 `<DotLoader label="…" />`를 보여 준다. "불러오는 중…" 문구나 회전 아이콘을 따로 만들지 않는다. 버튼 안 진행 표시(제출 중, 더 보기)는 예외로 버튼 문구를 바꾼다.
- 입력값으로 검색·필터하면 `useDebounce`(`lib/ui/use-debounce.ts`, 250ms)를 거친 값을 쓴다. 입력값과 debounce 값이 다른 동안은 결과 자리에 `DotLoader`를 보여 준다.
- `lib/ui/route-boundaries.test.ts`가 세그먼트별 `loading.tsx`·`error.tsx`와 fallback 없는 `<Suspense>`를 검사한다.
