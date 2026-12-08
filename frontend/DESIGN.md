# DESIGN.md — KOSIS 통계 AI 화면 디자인 명세 (Light Glow)

이 문서는 `frontend/`에 화면·컴포넌트를 새로 만들거나 고칠 때 **반드시** 따르는 명세다.
사람과 에이전트(Claude 등) 모두 코드를 쓰기 전에 읽는다. 여기 없는 값을 새로 지어내지 않는다.

- 값의 단일 출처: [`app/globals.css`](app/globals.css)의 `@theme` 블록과 `:root` 변수. 이 문서는 그 값을 설명할 뿐이며, 값이 다르면 `globals.css`가 맞다.
- 디자인 시스템 원본(토큰·컴포넌트 프리뷰·브랜드북): [KOSIS 통계 AI Light Glow](https://claude.ai/artifact/9hN4w93WfEszvKxGmoPQko). 토큰 이름이 이 문서·`globals.css`와 같다.
- 적용 기록과 측정: [`plans/T3-71.md`](../plans/T3-71.md) (처음 다크 Dim으로 적용했다가 Change 2에서 라이트로 되돌림. 빛 인터랙션은 유지)
- 자동 검사: `python scripts/ui_tokens_check.py --fail` (레포 루트에서). 대비 12쌍과 금지 색 클래스 수를 본다.

문서의 낱말 뜻: **반드시** = 어기면 리뷰에서 되돌린다. **하지 않는다** = 금지. **권장** = 이유가 있으면 달리해도 되지만 PR에 이유를 적는다.

---

## 1. 원칙

1. **밝고 조용한 바탕.** 바탕은 밝은 회청색(`canvas`)에 양옆으로 옅은 파란 빛(`brand-100`)이 번지고, 그 위의 박스는 모두 뒤의 도면 격자가 비치는 투명한 흰 유리(7.0)다. 쉬는 상태는 흰 유리 테두리와 옅은 그림자뿐이라 버튼·요소가 튀지 않는다.
2. **빛은 사용자 반응에만 켜진다.** hover·포커스·타이핑·활성 대화일 때만 KOSIS 블루 빛(테두리 glow, 도는 링, 옅은 파란 haze)이 켜지고, 반응이 끝나면 가라앉는다. 한 화면에서 가장 밝게 빛나는 것은 하나뿐이다(보통 포커스된 입력창).
3. **굵고 분명하게.** 제목과 숫자는 굵게(600–700), 자간을 좁게 쓴다. 한 카드에서 숫자 하나가 주인공이다.
4. **숫자는 코드가, 출처는 항상.** 화면은 서버가 준 숫자 문자열을 그대로 보여 준다. 화면에서 다시 계산하거나 반올림하지 않는다. 모든 답에는 출처 줄이 붙고, 자료가 없으면 없다고 보여 준다(9장).
5. **테마는 하나(Light)다.** 다크 테마는 없다(T3-71에서 시도 후 되돌림: 어두운 바탕에서 버튼·요소가 너무 도드라짐). `dark:` 변형은 쓰지 않는다(`.dark` 조상 아래에서만 켜지므로 효과가 없다). OS 설정에 따라 바뀌는 색도 만들지 않는다.

---

## 2. 색

### 2.1 토큰 표

Tailwind 클래스는 토큰 이름 그대로다: `bg-surface`, `text-sub`, `border-line`, `bg-brand-600` 등.

**바탕(ground)**

| 토큰 | 값 | 쓰는 곳 | 하지 않는다 |
| --- | --- | --- | --- |
| `deep` | `#0f172a` | 운영자 사이드바(`bg-deep text-white`), 카카오 마크 원, 서버 꺼짐 알림 토스트 | 페이지·카드 바탕 |
| `canvas` | `#f5f7fb` | 페이지 바탕(`body`), 카드 안의 움푹한 영역(출처 박스, MetricTile) | — |
| `surface` | `#ffffff` | 보조 버튼, 입력 필드. 박스(카드·사이드바·다이얼로그)는 `surface`가 아니라 유리(7.0) | 컨테이너 박스 바탕 |
| `surface-2` | `#eef2f8` | hover 채움, 회색 배지, 중단 버튼, 닫기 버튼 hover | `mute` 글자의 바탕보다 진한 바탕을 새로 만들기 |
| `line` | `#e3e8f0` | 헤어라인: 카드 테두리, 구분선(`border-t border-line`, `divide-line`) | 조작 요소의 유일한 경계 |
| `line-strong` | `#8a94a6` | 반드시 보여야 하는 조작 경계: 꺼진 스위치 트랙, 테두리만 있는 입력 (3.06:1) | 장식선 |

**글자(text)**

| 토큰 | 값 | 쓰는 곳 | 최저 대비 |
| --- | --- | --- | --- |
| `ink` | `#0f172a` | 본문, 제목, 숫자 | 16.65:1 (canvas) |
| `sub` | `#4b5565` | 보조 문장, 설명, 표 셀, 범례 | 6.71:1 (surface-2) |
| `mute` | `#636b7c` | placeholder, 캡션, 메타 줄, 라벨, 아이콘 버튼 | 4.76:1 (surface-2) — **하한선** |

`mute`는 `surface-2`보다 진한 바탕에 쓰지 않는다. 그런 바탕이 필요하면 `sub`를 쓴다.

**KOSIS 블루(빛)**

| 토큰 | 값 | 쓰는 곳 | 하지 않는다 |
| --- | --- | --- | --- |
| `brand-50` | `#eef4ff` | 파란 바탕(wash): 사이드바 현재 항목, 파란 배지, ghost 버튼 hover | 글자색 |
| `brand-100` | `#dbe7fe` | 진행 안 된 단계 막대, 검색어 하이라이트 바탕, haze 바깥쪽 | 글자색 |
| `brand-200` | `#bfd3fe` | 차트의 "나머지" 막대, `.lit` hover 테두리 | 글자색 |
| `brand-300` | `#93b4fd` | haze 안쪽, 도는 링의 끝 색 | 글자색(대비 부족) |
| `brand-500` | `#3b74f6` | **광원**: 완료 단계 막대, 빛 링·후광의 색, 아이콘 타일 그라디언트 위쪽 | 흰 글자를 얹는 채움(4.2:1로 미달) |
| `brand-600` | `#2257e8` | **채움**: 주 버튼(→`brand-700` 그라디언트), 선택된 칩, 사용자 말풍선, 켜진 스위치. 위 글자는 `text-white`(5.84:1) | — |
| `brand-700` | `#1b45c4` | 채움의 눌림(`active:`), 그라디언트 아래쪽 | — |
| `brand-fg` | `#2257e8` | **파란 글자**: 링크, 강조 낱말, 파란 아이콘. 키보드 포커스 선 | 넓은 채움(그건 `brand-600`) |
| `accent-fg` | `#1b45c4` | `brand-50` 위 글자(파란 배지, 단계 라벨) | — |
| `glow` | `#ffffff` | 파란 타일 위 아이콘 | 흰 바탕 위 글자 |

> **규칙: 파란 글자는 `text-brand-fg`, 파란 채움은 `bg-brand-600`.** 값이 같아도 역할이 다르다. 다크로 되돌아가거나 값이 갈라져도 깨지지 않게 이름으로 구분해서 쓴다. `text-brand-600`·`text-brand-700`은 쓰지 않는다.

**상태(status)** — 색만으로 뜻을 전하지 않는다. 반드시 낱말이나 아이콘을 함께 둔다(초록·빨강은 밝기 차이가 작아 색맹 사용자에게 구분되지 않는다).

| 뜻 | 글자 토큰 | 바탕 토큰 | 테두리 | 쓰는 곳 |
| --- | --- | --- | --- | --- |
| 성공 | `text-success` `#047857` | `bg-success-wash` `#ecfdf5` | `border-success/40` | "계산 완료" 배지, 좋아진 변화, 정상 점(`bg-success`) |
| 주의 | `text-warning` `#92400e` | `bg-warning-wash` `#fffbeb` | `border-warning/40` | 부분 답, 기간 불일치, 차트 안내, 비회원 안내 |
| 위험 | `text-danger` `#b91c1c` | `bg-danger-wash` `#fef2f2` | `border-danger/20·40·60` | 거절·오류 아이콘, 오류 문구, 탈퇴 경고 |
| 위험 채움 | `text-white` | `bg-danger-fill` `#dc2626`, hover `bg-danger-fill-hover` `#b91c1c` | — | 되돌릴 수 없는 버튼(탈퇴·삭제 확정)만 |

**카카오** — 로그인 버튼에만 쓴다: `bg-kakao`(`#fee500`) + `text-on-kakao`(`#191600`). 노랑 위에 `text-ink`를 쓰지 않는다(ink는 밝은 색이다).

### 2.2 허용 조합(글자 / 바탕)

새 조합은 `scripts/ui_tokens_check.py`의 `PAIRS`에 넣어 4.5:1(24px 이상·굵은 19px 이상은 3:1)을 확인한다.

| 글자 | 바탕 | 대비 |
| --- | --- | --- |
| `ink` | `canvas` / `surface` | 16.65 / 17.85 |
| `sub` | `canvas` / `surface` / `surface-2` | 7.03 / 7.54 / 6.71 |
| `mute` | `canvas` / `surface` / `surface-2` / `brand-50` | 4.99 / 5.35 / 4.76 / 4.85 |
| `brand-fg` | `canvas` / `surface` | 5.44 / 5.84 |
| `white` | `brand-600` / `brand-700` | 5.84 / 7.79 |
| `accent-fg` | `brand-50` | 7.06 |
| `success` / `warning` / `danger` | 각자의 `-wash` | 5.21 / 6.84 / 5.91 |
| `danger` | `surface` | 6.47 |
| `line-strong` (경계) | `surface` | 3.06 (3:1 이상 필요) |
| 포커스 선 `brand-fg` | `surface` | 5.84 (3:1 이상 필요) |

### 2.3 쓰지 않는 색 클래스

- Tailwind 기본 팔레트 단계: `gray-*`, `slate-*`, `zinc-*`, `red-*`, `rose-*`, `amber-*`, `yellow-*`, `emerald-*`, `green-*`, `blue-*`, `sky-*`, `orange-*` 전부. 대신 2.1의 의미 토큰을 쓴다.
- `bg-white`, `text-black`, `bg-black`. 카드 바탕은 `glass`다(7.0).
- 임의 hex 클래스(`bg-[#...]`, `text-[#...]`). 필요한 색이 없으면 10장 절차로 토큰을 추가한다.
- `--color-white`를 `@theme`에서 덮어쓰는 것. `text-white` 20여 곳이 한꺼번에 깨진다.

**허용 목록(예외)** — 바탕과 상관없이 맞는 것만: `text-white`, `text-white/40·50·60`(운영자 사이드바), `bg-white/5`, `bg-white/10`, `border-white/10`(운영자 사이드바 위 반투명), `bg-gray-900/40`(다이얼로그 오버레이). 이 목록을 늘리려면 `ui_tokens_check.py`의 `ALLOWED`와 이 문서를 함께 고친다.

---

## 3. 글자(타이포그래피)

- 서체: **D2Coding**(`font-sans`, `app/layout.tsx`가 jsDelivr `joungkyun/font-d2coding@1.3.2`를 불러온다, family `"D2 coding"`, 400·700). 다른 서체를 추가하지 않는다.
- `font-mono`도 같은 D2Coding이다(`--font-mono: var(--font-sans)`). 핵심 수치 숫자·최근 대화 번호·랜딩 도면 라벨에 쓰는 클래스는 그대로 `font-mono`를 둔다.
- 크기는 아래 단계만 쓴다. 새 크기를 만들지 않는다.

| 역할 | 클래스 | 굵기·자간 | 예 |
| --- | --- | --- | --- |
| 답의 핵심 수치 | `text-[40px] leading-none` | `font-bold tracking-tight` | `0.55` + 단위 `text-xl font-semibold text-sub` |
| 랜딩 헤드라인 | `.landing-headline` (42–79px, 폭에 따라) | `font-bold`, 자간 −0.06em | "대한민국의 지금," (`/`만, T3-75) |
| 랜딩 스토리 질문 | `.landing-question` (34–70px) | `font-bold`, 자간 −0.06em | "2023년 합계출산율은 얼마였을까?" (`/`만) |
| 홈 헤드라인 | `text-xl leading-tight` + 끝에 `landing-caret` | `font-bold tracking-tight` | "표 이름을 몰라도 됩니다." |
| 대시보드 숫자 | `text-[28px]`, `text-2xl` | `font-semibold tracking-tight` | 운영자 지표 |
| 헤더 제목 | `text-lg md:text-xl` | `font-semibold tracking-tight` | AppShell `title` |
| 카드·알림 제목 | `text-[17px]` | `font-semibold` | Notice 제목, 오류 카드 |
| 패널·기능 카드 제목 | `text-[15px]` | `font-semibold` | Panel |
| 본문 | `text-[15px] leading-relaxed` | 400 | 답 문장, 입력창 |
| 기본 UI | `text-sm`(14) / `text-[14px]` | 400–500 | 버튼, 사이드바 항목, 알림 본문 |
| 보조 | `text-[13px]` | 400–500 | 설명, 칩, 출처, 링크 |
| 메타·라벨 | `text-xs`(12) | 400–500 | 배지, 기준 기간, `Label` |
| 그룹 라벨 | `text-[11px] uppercase tracking-wider` | `font-semibold text-mute` | 사이드바 "기타" |

- 17px 이상 제목에는 `tracking-tight`를 붙인다.
- 숫자 표시는 서버 문자열 그대로(`display` 필드, 단위·쉼표 포함). 화면에서 `toFixed`·`toLocaleString`으로 다시 만들지 않는다. 단, 운영자 화면의 개수 합계처럼 화면이 직접 센 값은 `toLocaleString("ko-KR")`을 쓴다.

---

## 4. 간격·레이아웃

### 4.1 화면 뼈대 (`components/app-shell.tsx`)

모든 고객 화면은 `AppShell`로 감싼다. 새 화면이 자기 레이아웃을 따로 만들지 않는다. 예외는 랜딩 `/`(`components/landing/`, T3-75) 하나다: 서비스 소개 화면이라 사이드바 없이 자기 헤더를 쓰고, 새 대화 화면은 `/main`이다.

| 부분 | 값 |
| --- | --- |
| 사이드바 | `w-64`(256px), `glass-pane`, `border-r border-line`, `md`(768px) 이상에서만 보임 |
| 헤더 | `h-[72px]`, `sticky top-0 z-20`, `glass-pane`(사이드바와 같은 유리), `border-b border-line`, 좌우 `px-4 md:px-8` |
| 본문 | `main`의 `p-4 md:p-8` |
| 대화·콘텐츠 열 | `mx-auto max-w-3xl`, 블록 간격 `gap-5` |
| 홈(새 대화) | 헤드라인·입력창·추천 질문만, 왼쪽 정렬. 왼쪽 끝은 main 안쪽 여백에서 10px 더 들어간 곳, 위는 첫째 가는 선(40px). md 이상은 모든 화면의 본문 칸이 main 너비의 85%, 그 아래는 `max-w-[760px]`: `pt-6 pl-[10px] md:pt-2 md:w-[85%] md:max-w-none` |
| 768px 미만 | 사이드바는 헤더 ☰로 여는 서랍(`MobileNav`). 가로 넘침 0 |

브레이크포인트는 `md`(768) 하나를 기준으로 쓴다. `lg`는 헤더 검색을 보이는 데에만 쓴다(`HeaderSearch`: 평소엔 검색 아이콘 버튼, 누르면 `w-72` 검색창이 펼쳐지고 Esc·빈 칸에서 포커스가 빠지면 다시 접힌다. `/search`에서는 펼친 채로 둔다).

### 4.2 간격 단위

Tailwind 4px 단위만 쓴다. 자주 쓰는 값:

| 용도 | 값 |
| --- | --- |
| 아이콘–글자, 배지 안 | `gap-1`·`gap-1.5`(4–6px) |
| 버튼 사이, 칩 사이 | `gap-2`(8px) |
| 사이드바 항목 안 | `gap-3 px-3`(12px) |
| 카드 안 여백 | `p-6`(24px). 작은 카드는 `p-5`, 오류 카드도 `p-6` |
| 카드 안 블록 사이 | `space-y-5`, 구획은 `border-t border-line pt-5`/`pt-6` |
| 섹션 사이 | `mt-10` |

---

## 5. 모서리

`--radius`는 `0.5rem`이고 Tailwind 단계는 이 값에서 계산된다.

| 클래스 | 실제 값 | 쓰는 곳 |
| --- | --- | --- |
| `rounded-md` | 6.4px | 배지, 작은 아이콘 버튼(닫기·더보기) |
| `rounded-lg` | 8px | 버튼(기본), 사이드바 항목 |
| `rounded-xl` | 11.2px | 아이콘 버튼(`size-10`), 출처 박스, MetricTile, 검색창 |
| `rounded-2xl` | 14.4px | 카드(`Card`), 다이얼로그, 사용자 말풍선(`rounded-br-md`로 꼬리) |
| `rounded-3xl` | 24px | 입력창(Composer, 홈 입력창)만 |
| `rounded-full` | 원·알약 | 칩, 아이콘 원, 스위치, 상태 점 |

---

## 6. 그림자와 빛(glow)

그림자는 두 종류다. **높이**는 옅은 coal grey 그림자(`rgba(31, 35, 41, …)`, 파란 끼 없음), **반응**은 파란 빛(`glow-*`)이다. 파랑은 반응에만 쓰고 높이 그림자에는 쓰지 않는다. 둘을 섞어 새 그림자를 만들지 않는다.

| 토큰(클래스) | 쓰는 곳 |
| --- | --- |
| `shadow-elev-1` | 답 카드 쉬는 상태 |
| `shadow-elev-2` | 입력창(Composer, 홈 입력창), 위에 뜨는 것 |
| `shadow-glow-sm` | hover한 버튼·칩·보조 버튼의 테두리 빛 |
| `shadow-glow-md` | 포커스된 `.lit` 표면의 후광(자동으로 붙음, 직접 쓰지 않음) |
| `shadow-glow-lg` | 타이핑 중인 입력창의 전송 버튼(`group-data-typing:shadow-glow-lg`). 화면에 하나만 |

- glow는 반응할 때만 붙인다(`hover:`, `group-data-typing:`, 선택 상태). 쉬는 상태 요소에 glow를 상시로 붙이지 않는다. 예외는 선택된 칩(`aria-pressed`/active)과 완료된 단계 막대다.
- 다이얼로그는 기존 `shadow-2xl`을 그대로 쓴다.

---

## 7. 빛 인터랙션 시스템

빛 효과는 CSS 클래스 3개와 훅 1개로만 만든다. 컴포넌트마다 효과를 새로 짜지 않는다.

### 7.0 유리 박스 (`.glass`)

컨테이너 박스는 흰 단색(`surface`)이 아니라 반투명 유리다. 유리는 뒤에 빛이 있어야 유리로 보이므로 `body`에 양옆 haze(`brand-100`)를 깐다. 뒤의 도면 격자가 비쳐야 하므로 블러는 3px로 얇게 둔다(18px이면 1px 격자선이 사라져 흰 판처럼 보인다). 값은 `globals.css` `:root`의 `--glass-*`(반투명이라 `@theme` 색 토큰이 아님)와 `--shadow-elev-glass`.

| 클래스 | 쓰는 곳 | 구현 |
| --- | --- | --- |
| `glass` | `Card`, 검색 화면 검색창, 오류 화면·로그인 상자, 운영자 안내 | `--glass-top`(흰 45%)→`--glass-bottom`(흰 30%) 세로 그라디언트, `blur(3px) saturate(160%)`, 1px `--glass-edge`(흰 80%), `shadow-elev-glass`(위쪽 흰 하이라이트 + 옅은 coal grey 그림자) |
| `glass-strong` | `Dialog`, 서랍, 계정 메뉴 | 같은 유리를 흰 85%→70%, `blur(16px)`로 진하게. 바쁜 화면 위에 뜨는 것이라 뒤가 덜 비쳐야 함 |
| `glass-pane` | 사이드바 | 채움·블러만. 구분선은 자기 `border-r border-line` |
| `glass-inset` | 유리 안의 패널: `SourceBlock`, 거절 안내 상자, 피드백 입력 | 흰 60%→45%, 흰 테두리, 위쪽 하이라이트 |

- **하한선**: haze가 `brand-100`까지만 진하므로 `--glass-bottom` 0.3에서 `mute` 4.59:1, 0.2까지 4.5:1을 지킨다. haze를 `brand-200`으로 올리면 0.3에서 4.03:1로 미달이라 올리지 않는다. `mute` 글자는 haze 위에 바로 두지 않고 유리 위에만 둔다.
- `backdrop-filter`를 못 쓰는 브라우저에서는 흰 85% 단색으로 채운다.
- 입력 필드·보조 버튼·칩·배지는 박스가 아니라 컨트롤이라 그대로 둔다.

### 7.1 `.lit` — 반응하는 유리 표면

| 상태 | 일어나는 일 | 구현 |
| --- | --- | --- |
| 쉼 | 7.0의 유리(`glass`와 같은 채움·흰 테두리·`shadow-elev-glass`) | `--glass-top`→`--glass-bottom`, `backdrop-filter: var(--glass-blur)` |
| hover | 포인터 아래에 반경 260px 옅은 파란 빛(`brand-500` 10%)이 고이고 테두리가 `brand-200`이 됨 | `::after` 방사형 그라디언트, `--mx`/`--my` |
| 포커스(`:has(:focus-visible)`, 키보드 포커스·입력창만. 마우스 클릭한 버튼은 켜지 않음) | 테두리를 따라 `brand-200`→`brand-500`→`brand-700`→`brand-300` 빛이 5초에 한 바퀴 돎 + 바깥 후광 `glow-md` + 유리가 진해짐(`glass-strong`과 같은 채움) | `::before` conic 그라디언트 + 마스크, `@property --lit-angle` |
| 타이핑(`[data-typing]`) | 링이 1.4초에 한 바퀴로 빨라짐, 마지막 입력 900ms 뒤 해제 | `useLit().typing(e)` |

변형: 없음. 예전 `.lit.lit-solid`(흰 단색 카드)는 T3-75 유리 전환에서 뺐다. 답 카드도 유리다.

**쓰는 곳(허용 목록)**: 입력창(홈·하단 Composer), 헤더 검색창, 답 카드(`ResultCard`).
새 곳에 붙이려면 "사용자가 지금 입력하거나 읽는 주 대상인가"를 확인한다. 목록·표의 행, 버튼, 배지, 사이드바에는 `.lit`을 쓰지 않는다. 버튼·칩은 `hover:shadow-glow-sm`로 충분하다.

**규칙**
- `.lit` 요소는 자기 `::before`·`::after`를 쓰지 않는다(빛이 쓴다). 그 안에 `before:`·`after:` 유틸리티를 붙이지 않는다.
- 모서리는 요소의 `rounded-*`를 따른다(`border-radius: inherit`). 반드시 `rounded-*`를 함께 준다.
- `.lit`은 `position: relative; isolation: isolate`를 만든다. 안의 절대 위치 요소는 이 상자를 기준으로 잡힌다.
- `overflow-hidden`을 `.lit`에 주지 않는다. 링이 테두리 밖 1px에 그려지므로 잘린다.
- 포커스 규칙(`.lit:has(:focus-visible)`)은 일부러 CSS 레이어 밖에 있다. Tailwind 유틸리티(`shadow-*`, `border-*`, `bg-*`)를 이겨야 하기 때문이다. 이 블록을 `@layer` 안으로 옮기지 않는다.
- 같은 화면에서 동시에 도는 링은 하나다(포커스는 한 곳에만 있으므로 자연히 지켜진다). 포커스 없이 링을 돌리지 않는다.

### 7.2 `useLit` 훅 (`lib/ui/use-lit.ts`)

```tsx
"use client";
import { useLit } from "@/lib/ui/use-lit";

export function AskBox() {
  const lit = useLit();
  const [text, setText] = useState("");
  return (
    // group: 안쪽 요소가 group-data-typing: 으로 타이핑 상태를 읽을 수 있게
    <form onPointerMove={lit.onPointerMove} className="lit group rounded-3xl p-2 pl-4 shadow-elev-2">
      <textarea
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          lit.typing(e); // 가장 가까운 .lit 조상에 data-typing을 붙였다 뗀다
        }}
      />
      <button type="submit" className="... duration-500 group-data-typing:shadow-glow-lg">전송</button>
    </form>
  );
}
```

- ref를 받지 않는다. `typing(e)`는 `e.currentTarget.closest(".lit")`을 찾는다. 그러므로 입력 요소는 반드시 `.lit` 안에 있어야 한다.
- `data-typing`은 DOM에 직접 쓴다. 타이핑 상태를 React state로 옮기지 않는다(키마다 다시 그리게 된다).
- 포인터 빛이 필요 없는 `.lit`(예: 포인터를 안 쓰는 화면)은 `onPointerMove`를 생략해도 된다. 빛은 위쪽 가운데에 고정된다.

### 7.3 `.lit-surface` — 활성 대화 배경 빛

콘텐츠 열에 `lit-surface`를 주고 `data-active`를 붙이면, 위쪽 가장자리에서 레퍼런스의 패널 뒤 빛 띠 같은 옅은 파란 haze(`brand-300`→`brand-100`, blur 48px, 불투명도 0.55)가 900ms 동안 차오른다. 홈 hero는 처음부터 `data-active`로 두고, 대화 열은 화면이 뜬 다음 프레임에 붙여 전환이 보이게 한다.

```tsx
const [lit, setLit] = useState(false);
useEffect(() => {
  if (!hasTurns) return;
  const frame = requestAnimationFrame(() => setLit(true)); // 다음 프레임: 전환이 실제로 보이게
  return () => cancelAnimationFrame(frame);
}, [hasTurns]);
<div className="lit-surface ..." data-active={lit || undefined}>…</div>
```

한 페이지에 하나만, 홈 hero 열이나 대화 열에만 쓴다(사이드바·헤더 제외).

### 7.4 랜딩 스케치 빛 (`/`만, T3-75)

랜딩 히어로의 도시 도면은 `/landing/city-sketch.webp`의 알파를 CSS `mask`로 쓰고 `brand-500`으로 칠한다(`.landing-sketch-base`). 포인터 아래 반경 185px 원 안에서만 `brand-700` 사본과 십자선이 보인다(`.landing-sketch-hot`, `HeroSketch`가 `--px`/`--py`를 프레임당 한 번 DOM에 씀). 포인터 반응에만 켜지는 빛이라 1장 원칙 2와 같고, `.lit` 표면이 아니라 장식이다. 터치 기기·reduced-motion에서는 정지된 도면만 보인다. 반응 없이 스스로 생기는 빛(시안의 idle 점)은 쓰지 않는다.

### 7.5 빛이 아닌 반응 (모든 조작 요소)

| 요소 | hover | 포커스(키보드) | 누름 | 비활성 |
| --- | --- | --- | --- | --- |
| 주 버튼 | `hover:shadow-glow-sm` (쉼: `from-brand-600 to-brand-700` 그라디언트 + 옅은 coal grey 그림자) | `focus-visible:outline-2 outline-offset-2 outline-brand-fg` | `active:from-brand-700` | `disabled:opacity-50`(전송 버튼은 40) |
| 보조 버튼 | `hover:border-brand-fg hover:shadow-glow-sm` | 위와 같음 | — | 위와 같음 |
| ghost 버튼 | `hover:bg-brand-50 hover:text-ink` | 위와 같음 | — | 위와 같음 |
| 칩 | `hover:border-brand-fg hover:text-ink hover:shadow-glow-sm` | 위와 같음 | 선택: `bg-brand-600 border-brand-500 text-white shadow-glow-sm` | `disabled:cursor-default` |
| 사이드바 항목 | `hover:bg-surface-2 hover:text-ink` | 기본 outline | 현재: `bg-brand-50 font-semibold text-ink` + 왼쪽 2px `brand-fg` 빛 막대 | — |
| 링크 | `hover:underline` | 기본 outline | — | — |
| 스위치 | — | `focus-visible:ring-4 ring-brand-fg/70` | 켜짐: `bg-brand-600` | — |

- 키보드 포커스 표시는 반드시 있다. `outline-none`만 주고 대체 표시를 안 주는 것은 하지 않는다.
- hover로 위치·크기를 바꾸지 않는다(테두리·그림자·색만). 레이아웃이 흔들리지 않게 한다.
- `transition-colors`만 주면 그림자가 튄다. glow를 쓰는 요소는 `transition-[color,background-color,border-color,box-shadow]`를 쓴다.

---

## 8. 모션

| 항목 | 값 |
| --- | --- |
| 이징 | `--lit-ease: cubic-bezier(0.2, 0.8, 0.2, 1)` |
| 빠른 전환(색·hover) | 150–160ms (Tailwind 기본 `transition`) |
| 빛 전환(링 켜짐, 후광, 전송 버튼 glow) | 480–500ms (`duration-500`) |
| 배경 빛 차오름 | 900ms |
| 링 회전 | 포커스 5s/바퀴, 타이핑 1.4s/바퀴 |
| 등장·스크롤·카운터 | `motion` 라이브러리(T3-64): `components/motion/*`. `LazyMotion`으로 지연 로딩 |

**`prefers-reduced-motion` (반드시)**
- CSS: `globals.css` 끝의 `@media (prefers-reduced-motion: reduce)` 블록이 링 회전을 끄고(정지된 `brand-fg` 테두리만 남김), 배경 빛 전환을 끈다. 새 CSS 애니메이션을 추가하면 이 블록에 꺼짐 규칙을 함께 넣는다.
- JS: `app/providers.tsx`의 `MotionConfig reducedMotion="user"`가 `motion` 컴포넌트를 처리한다. 직접 만든 JS 애니메이션은 `useReducedMotion()`(motion) 또는 `matchMedia("(prefers-reduced-motion: reduce)")`로 확인하고 바로 최종 상태를 보여 준다. 카운터는 최종 값을 서버 문자열 그대로 바로 보여 준다.
- 무한 반복 애니메이션은 포커스·진행 중처럼 끝이 있는 상태에서만 돈다.

---

## 9. 데이터 표시 규칙 (CLAUDE.md 설계 원칙의 화면 쪽)

- **출처**: 답·부분 답·거절 카드에는 `SourceBlock`(`KOSIS / 조사명 / 통계표명` + `원표 보기` 링크)을 반드시 둔다. 새 답 표시 모듈도 같은 컴포넌트를 쓴다.
- **숫자**: 서버의 `display`·`value` 문자열을 그대로 쓴다. 단위가 붙은 문자열을 쪼개 다시 붙이지 않는다. 차트 라벨도 `display`를 쓴다.
- **없음**: 값이 없으면 "데이터 없음"(`text-mute`)이나 거절 카드로 보여 준다. 0이나 빈 막대로 대신하지 않는다.
- **결과 종류**: `answered`(초록 "계산 완료") / `partial`(주의 "일부만 답변") / `clarify` / `refused` / `failed`(위험) 다섯 가지를 `ResultCard`가 고른다. 새 종류를 화면에서 만들지 않는다.

---

## 10. 컴포넌트 레시피

새 모듈은 아래 컴포넌트를 먼저 재사용한다. 같은 역할의 컴포넌트를 새로 만들지 않는다. 한 파일에 컴포넌트 하나(frontend 규칙).

### 10.1 기본 요소 (`components/ui/`)

**Button** (`components/ui/button.tsx`, cva)

| variant | 클래스 요점 | 쓰는 곳 |
| --- | --- | --- |
| `default` | `bg-linear-to-b from-brand-600 to-brand-700 text-white` + 위쪽 안쪽 하이라이트 + 옅은 coal grey 그림자, hover glow, `active:from-brand-700` | 화면당 주 행동 하나 |
| `secondary` | `bg-surface border-line text-ink`(흰 버튼), hover `border-brand-fg` + glow | 보조 행동 |
| `ghost` | `text-sub`, hover `bg-brand-50 text-ink` | 툴바, 덜 중요한 행동 |
| `destructive` | `bg-danger-fill text-white` | 되돌릴 수 없는 확정 |
| `destructive-outline` | `border-danger/40 bg-surface text-danger` | 위험 행동의 첫 단계 |
| `link` | `text-brand-fg underline-offset-4 hover:underline` | 글 속 행동 |

크기: `sm` 32px(`text-[13px]`), `default` 40px(`text-sm`), `lg` 44px(`text-[15px]`), `icon` 40px 정사각 `rounded-xl`, `icon-sm` 32px. 아이콘은 16px(`size-4`, 자동). 아이콘만 있는 버튼은 `aria-label`을 반드시 준다.
**하지 않는다**: 주 버튼 둘을 나란히 두기, `className`으로 버튼 색을 덮어쓰기(새 variant가 필요하면 cva에 추가).

**Chip** (`components/ui/chip.tsx`) — `h-8 rounded-full px-3.5 text-[13px] font-medium`. 쉼 `border-line bg-surface/60 text-sub`, 선택(`active`) `bg-brand-600 text-white shadow-glow-sm`. 예시 질문, 필터.

**Badge** (`components/ui/badge.tsx`) — `h-6 rounded-md px-2 text-xs font-medium`. 톤: `gray`(surface-2/sub), `blue`(brand-50/accent-fg), `green`, `amber`, `red`(각 `*-wash` 바탕 + 같은 색 글자). 두 낱말 이하.

**Card** (`components/ui/card.tsx`) — `glass rounded-2xl`. 안 여백은 쓰는 쪽에서 `p-5`/`p-6`. 빛이 필요하면 `lit`을 더한다(7.1 허용 목록 안에서만).

**Dialog** (`components/ui/dialog.tsx`) — Radix. `glass-strong rounded-2xl p-6 shadow-elev-2`, 크기 `sm|md|lg`, 오버레이 `bg-gray-900/40 backdrop-blur-[2px]`. 다이얼로그를 직접 만들지 않고 이것을 쓴다.

**Switch** (`components/settings/setting-switch.tsx`) — 트랙 `h-6 w-11 rounded-full bg-line-strong`, 켜짐 `bg-brand-600`, 엄지 `bg-surface`.

### 10.2 답·대화

| 컴포넌트 | 파일 | 요점 |
| --- | --- | --- |
| 사용자 말풍선 | `components/chat/chat.tsx` | 오른쪽 정렬, `max-w-[80%] rounded-2xl rounded-br-md bg-linear-to-b from-brand-600 to-brand-700 text-white text-[15px]` + coal grey 그림자 |
| 답 카드 | `components/chat/answer/result-card.tsx` | `Card` + `lit p-6 space-y-5`(유리). 위: "해석된 질문" + 배지 + 복사, 가운데: 결과 종류별 본문, 아래: `SourceBlock`, 피드백 |
| 단계 막대 | `components/chat/answer/steps.tsx` | 4칸 `h-1.5 rounded-full`. 완료 `bg-brand-500` + 파란 빛, 대기 `bg-brand-100` |
| 핵심 수치 | `components/chat/answer/answered.tsx` | 라벨(`Label`) → 숫자 `text-[40px] font-bold` + 단위 `text-xl text-sub` → `기준 기간` `text-xs text-mute` |
| 알림 | `components/chat/answer/notice.tsx` | 40px 원 아이콘(톤 `brand|amber|red|gray`) + `text-[17px]` 제목 + `text-sm text-sub` 본문 |
| 출처 | `components/chat/answer/source-block.tsx` | `rounded-xl bg-canvas px-4 py-3`, 라벨 "출처", `text-[13px]`, `원표 보기` `text-brand-fg` + 외부 링크 아이콘 13px |
| 라벨 | `components/chat/answer/label.tsx` | `text-xs font-medium text-mute` |
| 입력창 | `components/chat/composer.tsx`, 홈은 `chat.tsx`의 `Home` | `lit group rounded-3xl shadow-elev-2`, 전송 `size-10 rounded-xl bg-brand-600` + `group-data-typing:shadow-glow-lg`, 중단 버튼 `bg-surface-2`. Enter 전송, Shift+Enter 줄바꿈, IME 조합 중(`isComposing`)에는 보내지 않음 |

### 10.3 탐색·뼈대

| 컴포넌트 | 파일 | 요점 |
| --- | --- | --- |
| 화면 뼈대 | `components/app-shell.tsx` | 4.1 참고 |
| 사이드바 | `components/nav/sidebar-content.tsx` | 항목 `h-10 rounded-lg px-3 text-[14px] gap-3`, 아이콘 18px `text-accent-fg`(로고 심볼과 같은 `brand-700` 계열, 글자는 `sub`). 현재 항목 빛 막대(`before:` 2px `brand-fg` + `brand-500` 빛) |
| 헤더 검색 | `components/nav/search-form.tsx` | `lit h-10 rounded-xl px-3 text-sm`, 포커스 때 아이콘이 `accent-fg` |
| 서랍 메뉴 | `components/nav/mobile-nav.tsx` | 768px 미만, Radix Dialog |

### 10.4 운영자 화면 (`components/admin/`)

- 사이드바는 `bg-deep text-white`이고, 그 위 요소는 `text-white/40–60`, `bg-white/5·10`, `border-white/10`을 쓴다(허용 목록).
- 카드 묶음은 `Panel`(`Card p-6` + `text-[15px]` 제목, 오른쪽 위 `action`은 실제로 하는 일이 있을 때만 — 장식용 더보기 버튼 없음, T3-90), 작은 수치는 `MetricTile`(`rounded-xl bg-canvas p-3`)을 쓴다.
- 운영자 화면에는 `.lit` 빛을 쓰지 않는다(T3-71 범위: 색만 맞춤).

### 10.5 차트

Recharts와 직접 그린 SVG는 CSS 클래스를 못 받는 곳이 있어 hex 상수를 쓴다. **아래 값만** 쓰고, 새 색은 토큰 값과 같게 맞춘다.

| 역할 | hex | 대응 토큰 |
| --- | --- | --- |
| 강조 막대·점(질문한 항목) | `#2257e8` | `brand-600` (흰 라벨 5.8:1) |
| 나머지 막대 | `#bfd3fe` | `brand-200` |
| 여러 계열 순서 | `#2257e8`, `#93b4fd`, `#1b45c4`, `#3b74f6`, `#dbe7fe` | 첫 계열만 흰 라벨, 나머지는 `#0f172a` 라벨 |
| 축선·격자 | `#e3e8f0` (격자 `strokeDasharray="4 4"`) | `line` |
| 축 글자 | `#636b7c`, 12px | `mute` |
| 값 라벨 | `#4b5565` / 강조 `#0f172a` 600 | `sub` / `ink` |
| 툴팁 커서 | `#eef2f8` | `surface-2` |
| 원형 조각 구분선 | `#ffffff` | `surface` |
| 원형 강조 조각이 여럿일 때(순서대로) | `#2257e8`, `#0f172a`, `#4b5565` | `primary`, `secondary-foreground`, `muted-foreground` |
| 운영자 도넛(큰 것부터) | `#2257e8`, `#3b74f6`, `#93b4fd`, `#bfd3fe`, `#dbe7fe` | brand 600→100 |
| 운영자 영역 차트 | 선 `#2257e8`, 채움 `#3b74f6` 22%→0% | `brand-600`, `brand-500` |

- 차트 종류는 서버 ChartSpec(`kind`)이 정한다(T3-02). 화면이 종류를 바꾸지 않는다.
- 강조(`highlight`)는 한 계열·한 항목만 밝게 한다.

---

## 11. 아이콘

- KOSIS 아이콘 세트(`@/components/icons`, T3-75)만 쓴다. lucide·다른 세트·이모지를 쓰지 않는다. 이름은 lucide와 같다(`Search`, `History`, `KosisIcon` 타입 …).
- 모양: 로고 심볼처럼 **꽉 찬 몸체에 세부를 파낸** 형태(계산기의 자판처럼: 말풍선·자물쇠·원 경고·방패 …)와, 로고 테두리처럼 **2px 둥근 선**(화살표·체크·꺾쇠·메뉴). 24px 격자, 둥근 모서리 2–3.5px, 두 덩어리 사이 틈 1.25px. `strokeWidth`는 받되 무시한다.
- 원본: `frontend/assets/icons/*.svg`(디자인 도구용 에셋), React export는 `components/icons/index.ts`. 둘 다 `scripts/icons/build_icons.py`가 만든다(`uv run --with shapely python scripts/icons/build_icons.py`). 손으로 고치지 않고 스크립트의 도형을 고친다. 새 아이콘도 스크립트에 추가한다.
- 크기: 버튼 안 16px(자동), 배지 안 12px, 링크 옆 13px, 사이드바·기능 타일 18px, 알림 원 안 19px.
- 색은 글자색을 따른다(`currentColor`). 아이콘에 따로 색을 줄 때도 2장 토큰만 쓴다.
- 탐색 아이콘(사이드바 항목, 헤더의 사이드바 접기·검색·☰ 버튼)은 로고 심볼과 같은 `text-accent-fg`, hover는 `bg-brand-50` + `brand-700`. 본문·버튼 안 아이콘은 글자색을 따른다.
- 로고: `public/logo/`의 SVG 4종(가로 `kosis-horizontal-color`, 세로 `kosis-stacked-color`, 심볼 `kosis-icon-color`, 정사각 `kosis-color`). 심볼+글자 자리에는 `components/brand-logo.tsx`(`BrandLogo`, 가로형, 기본 높이 32px)를 쓴다. 남색 글자라 어두운 바탕(운영자 사이드바)에서는 `bg-surface` 타일 위에 둔다. 로고를 그려 만들거나 색을 바꾸지 않는다. 로그인 화면의 원형 아이콘(`AuthShell`)은 로고가 아니다.
- 카카오 마크: `bg-deep` 원 + `text-kakao` "K"(`kakao-mark.tsx`). 카카오 공식 로고를 다시 그리지 않는다.

---

## 12. 문구

- 존댓말 평서문: "표 이름을 몰라도 됩니다.", "요청하신 기간의 자료가 이 통계표에 없습니다".
- 버튼은 동사로: 질문하기, 바로 질문하기, 다시 시도, 원표 보기, 카카오로 로그인.
- 예시 질문은 사용자가 말하듯: "2023년 합계출산율은?", "최근 5년 혼인 건수 추이".
- 숫자에는 단위를 붙인다(0.55명, 2,270건). 날짜는 `2026.11.30`.
- 이모지를 쓰지 않는다(👍/👎 피드백 버튼은 아이콘으로 그린다).
- 오류는 무엇이 안 됐는지와 다음 행동을 함께: "응답을 마치지 못했습니다" + `다시 시도`.

---

## 13. 접근성 (반드시)

- 글자 대비 4.5:1 이상(24px 이상·굵은 19px 이상은 3:1). 테두리·포커스 표시·의미 있는 아이콘은 3:1 이상. 2.2 표 밖의 조합은 검사 스크립트로 확인한다.
- 상태는 색 + 낱말(또는 아이콘). 색만으로 성공·실패를 구분하지 않는다.
- 키보드: 모든 조작 요소에 보이는 포커스 표시. 다이얼로그·서랍은 Radix를 써서 포커스 가두기·Esc·포커스 복귀를 지킨다.
- 아이콘만 있는 버튼에는 `aria-label`. 장식 아이콘은 `aria-hidden`.
- `prefers-reduced-motion`을 지킨다(8장).
- 375px 폭에서 가로 넘침 0.

---

## 14. 새 모듈 체크리스트

PR을 열기 전에 하나씩 확인한다.

- [ ] 화면은 `AppShell` 안에 있고, 콘텐츠 열은 `mx-auto max-w-3xl`(또는 운영자 화면 규칙)을 따른다
- [ ] 색 클래스는 2.1 토큰만 쓴다. `gray-*`·`red-*`·`bg-white`·임의 hex 클래스가 없다
- [ ] 파란 글자는 `text-brand-fg`, 파란 채움은 `bg-brand-600` + `text-white`다
- [ ] 상태 표시는 `Badge`/`Notice` 톤과 낱말을 함께 쓴다
- [ ] 글자 크기·굵기는 3장 단계 안에 있다. 모서리는 5장, 간격은 4장 값이다
- [ ] 버튼·칩·배지·카드·다이얼로그는 `components/ui/`를 재사용했다
- [ ] hover·포커스·누름·비활성 상태가 7.5 표대로 있다. 키보드 포커스가 보인다
- [ ] `.lit`은 7.1 허용 목록 안에서만 썼고, 그 요소에 `overflow-hidden`·`before:`/`after:`가 없다
- [ ] 새 애니메이션은 reduced-motion에서 꺼진다
- [ ] 숫자는 서버 문자열 그대로이고, 답에는 `SourceBlock`이 있다
- [ ] 아이콘은 KOSIS 세트(`@/components/icons`), 크기는 11장 값이다
- [ ] 아래 명령이 모두 통과한다

```bash
python scripts/ui_tokens_check.py --fail
```

```bash
cd frontend && npx tsc --noEmit && npx eslint app components lib && npx jest && npx next build
```

```bash
bash scripts/verify.sh
```

- [ ] 브라우저에서 1280px·375px 화면, 포커스·타이핑 상태를 직접 봤다

---

## 15. 토큰을 추가·변경하는 절차

1. TASK.md 태스크 + `plans/<ID>.md`(plan-gate)로 이유와 대비 수치를 먼저 적는다.
2. `app/globals.css`의 `@theme`에 `--color-<이름>: #hex;`로 추가한다. 반투명 대신 `surface` 위에 합성한 **단색 hex**를 쓴다(대비 검사와 `/opacity` 수정자가 동작하도록).
3. shadcn 컴포넌트가 쓰는 값이면 `:root` 변수(`--card`, `--border` 등)도 함께 바꾼다. 안 바꾸면 Radix 컴포넌트가 옛 색으로 남는다.
4. 글자·바탕 조합이 새로 생기면 `scripts/ui_tokens_check.py`의 `ROLE`·`PAIRS`에 넣고 `--fail`로 통과를 확인한다.
5. 이 문서의 2장 표와 [디자인 시스템](https://claude.ai/artifact/9hN4w93WfEszvKxGmoPQko)의 `tokens.json`을 같은 값으로 고친다.
6. 차트 hex를 바꿨으면 10.5 표도 고친다.

---

## 16. 하지 않는다 (요약)

- 다크 테마, `dark:` 변형, OS 색 설정에 따른 분기
- Tailwind 기본 팔레트 단계, `bg-white`, 임의 hex 클래스, `--color-white` 덮어쓰기
- `text-brand-600`/`text-brand-700`(글자), `brand-500` 위 흰 글자
- 노랑(`kakao`) 위 `text-ink`
- 쉬는 상태 요소의 상시 glow, 포커스 없이 도는 링, 한 화면 두 곳 이상의 `glow-lg`
- `.lit`에 `overflow-hidden`·`before:`/`after:`, `.lit:has(:focus-visible)`을 `@layer` 안으로 옮기기
- hover로 위치·크기 바꾸기
- 화면에서 숫자 다시 계산·반올림, 출처 없는 답 카드
- 이모지, KOSIS 세트 밖 아이콘(lucide 포함), 로고 직접 그리기
- 보라색 그라디언트, 왼쪽 색 테두리 카드, 새 서체
