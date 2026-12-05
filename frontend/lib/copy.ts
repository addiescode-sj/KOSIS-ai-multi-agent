// Every sentence the customer screens show, in one place (admin screens keep their own wording).
// Voice: a kind but sharp assistant. Plain words instead of statistics jargon, "~해요" endings, short sentences.
// Never blame the user; when there is no answer, say why in one line and offer the next step.
// Numbers and table names never live here: they come from the backend as they are.

export const COPY = {
  app: {
    name: "KOSIS 통계 AI",
    description:
      "궁금한 통계를 평소 말로 물어보세요. KOSIS 통계표에서 정확한 수치를 찾아 출처와 함께 알려 드려요.",
    loading: "화면을 불러오고 있어요…",
  },

  // ── Landing (`/`, T3-75) ───────────────────────────────────────────────────────────────────────────────────────
  landing: {
    eyebrow: "A BLUEPRINT FOR BETTER ANSWERS",
    sheet: "KOSIS / NATIONAL STATISTICS / SHEET 01",
    headline: ["대한민국의 지금,", "정확한 숫자로", "그려내다"] as const,
    lead: [
      "궁금한 통계 질문을 물어보시면,",
      "국가통계 원표에서 수치를 확인하고",
      "출처까지 한 장의 도면처럼 펼쳐 보여 드려요.",
    ] as const,
    ask: "질문하러 가기",
    trace: [
      "> QUESTION → TABLE → CALCULATION → SOURCE",
      "> Every number has a place it came from_",
    ] as const,
    samples: "통계 예시 선택",
    verified: "VERIFIED DATA POINT",
    source: "출처",
    openSource: "원표 보기",
    storyLabel: "국가통계 질문 예시",
    storyEyebrow: "KOSIS / QUESTIONS",
    storyCaption: "우리가 통계에 묻는 것들",
    storyScroll: "SCROLL TO DRAW THE NEXT QUESTION ↓",
    storyHint: "스크롤해 보세요",
    footIntro: [
      "HOW THE ANSWER IS DRAWN",
      "질문에서 출처까지, 한눈에.",
    ] as const,
    steps: [
      { tag: "01 / ASK", text: "궁금한 통계를 평소 말로 질문" },
      { tag: "02 / VERIFY", text: "국가통계 원표에서 수치 확인" },
      { tag: "03 / TRACE", text: "계산 결과와 출처를 함께 제시" },
    ],
  },

  // ── Home ───────────────────────────────────────────────────────────────────────────────────────────────────────
  home: {
    // title: "새 대화",
    headline: [
      "궁금한 통계를 질문하시면",
      "정확한 통계 데이터",
      "를 찾아 드릴게요.",
    ] as const,
    placeholder: "궁금한 통계를 편하게 물어보세요",
    recent: "최근 대화",
    examples: [
      "2023년 합계출산율은?",
      "최근 5년 혼인 건수 추이",
      "출산율 0.7명대라던데 진짜야?",
      "2024년 서울 혼인 건수는?",
      "2027년 한국 관광객 수 예상 추이",
    ],
  },

  composer: {
    label: "질문",
    placeholder: "궁금한 통계를 편하게 물어보세요. 예: 2023년 합계출산율은?",
    followUp: "이어서 물어보세요. 예: 같은 기간 서울은?",
    send: "보내기",
    stop: "답변 멈추기",
  },

  // ── One chat turn ─────────────────────────────────────────────────────────────────────────────────────────────
  chat: {
    sub: {
      guest: "대화 · 이 탭에 저장돼요",
      saved: "대화 · 계정에 저장돼요",
      off: "대화 · 저장하지 않아요 (설정에서 바꿀 수 있어요)",
    },
    untitled: "새 대화",
    expired:
      "이전 대화는 시간이 지나 닫혔어요. 새 대화로 이어서 답해 드릴게요.",
  },

  // Progress while an answer is made (the 4 bars, then the search steps underneath)
  steps: ["질문 이해", "통계표 찾기", "수치 계산", "답변 정리"] as const,
  stepsLabel: (done: number, total: number) =>
    `${total}단계 중 ${done}단계 완료`,
  generating: {
    working: {
      title: "답을 찾고 있어요",
      text: "맞는 통계표를 찾고, 숫자는 코드로 직접 계산하고 있어요.",
    },
    reconnecting: {
      title: "연결을 다시 잇고 있어요",
      text: "답변 서버와 연결이 잠깐 끊겼어요.",
    },
    stopped: {
      title: "답변을 멈췄어요",
      text: "다시 물어보시면 처음부터 찾아 드릴게요.",
    },
    incomplete: {
      title: "답변이 중간에 멈췄어요",
      text: "끝까지 확인하지 못한 답이에요.",
    },
    // what phase 1 is reading (T3-105, readings in lib/chat/answer): not the source, which comes with the result
    reading: {
      label: "읽고 있는 표",
      retry: "다른 표로 다시 확인하고 있어요",
      recent: "최근 자료",
      by: "별",
    },
    // what the card is doing now, by the furthest step reached (T3-105, nowStep in lib/chat/answer)
    now: {
      read: "질문을 읽고 있어요",
      find: "관련 통계표를 찾고 있어요",
      narrow: "후보 표를 추리고 있어요",
      pick: "가장 알맞은 표를 고르고 있어요",
      check: "이 표로 답할 수 있는지 확인하고 있어요",
      compute: "숫자를 코드로 계산하고 있어요",
      write: "답변 문장을 쓰고 있어요",
      guide: "안내 문장을 쓰고 있어요",
    },
    reconnectNote: "자동으로 한 번 더 연결해 볼게요. 잠시만 기다려 주세요.",
    incompleteWarning:
      "아래 문장은 검증이 끝나지 않은 초안이에요. 숫자와 출처를 확인할 수 없으니 그대로 인용하지 말아 주세요.",
  },

  // ── How a turn ended (agent outcome) ───────────────────────────────────────────────────────────────────────────
  // answered: numbers came from code. unverified: the sentence's numbers were not checked against the table
  // (numbers_origin "model"). partial / clarify / refused / failed: see each block.
  result: {
    badge: {
      answered: "검증된 수치",
      unverified: "원표 확인 필요",
      partial: "일부만 답했어요",
      reusedTable: "이전 표로 이어서",
      degraded: "간단 검색으로 찾음",
    },
    headline: "핵심 수치",
    period: (p: string) => `기준 기간: ${p}`,
    answer: "답변",
    source: "출처",
    sources: (n: number) => `참고한 통계표 ${n}개`,
    openSource: "원표 보기",
  },

  unverified: {
    title: "숫자를 원표와 아직 대조하지 못했어요",
    text: "이 답의 숫자는 코드 검증을 거치지 않았어요. 인용하시기 전에 ‘원표 보기’에서 한 번 확인해 주세요.",
  },

  partial: {
    count: (total: number, ok: number) =>
      `${total}개 질문 중 ${ok}개에 답했어요`,
    answered: "답해 드린 내용",
    missed: "답하지 못한 내용",
  },

  clarify: {
    text: "정확한 숫자를 드리려면 조건을 하나만 더 알려 주세요.",
    hint: "원하는 선택지가 없으면 아래 입력창에 직접 적어 주세요.",
  },

  // Phase 1 RefusalReason → the card title. The body under it is the backend's own explanation.
  refusals: {
    no_period: "이 통계표에는 요청하신 기간의 자료가 없어요",
    no_item: "이 통계표에서 요청하신 항목을 찾지 못했어요",
    class_mismatch: "요청하신 구분은 이 통계표의 분류와 달라요",
    unit_mismatch: "단위가 서로 달라 함께 계산하지 않았어요",
    not_aggregatable: "이 지표는 더해서 합치면 뜻이 달라져요",
    causal: "원인이나 전망은 통계표만으로 답하기 어려워요",
    missing_value: "해당 칸은 값이 공개되지 않았어요",
    out_of_scope: "지금 가진 KOSIS 통계표에서는 찾기 어려운 내용이에요",
  } as Record<string, string>,
  // T3-109: refusals the agent's answer check made (same reasons as above, a different situation)
  checkRefusals: {
    region: "질문하신 지역의 값을 이 통계표에서 읽지 못했어요",
    calc: "이 계산은 아직 할 수 없어요",
  },
  refused: {
    unknown: "이 질문에는 정확한 숫자로 답하기 어려워요",
    available: "대신 확인할 수 있는 범위:",
    // a refusal can be wrong (오거절): always leave a way to ask again
    retry: "지표·지역·기간을 조금 더 구체적으로 적어 주시면 다시 찾아볼게요.",
    suggest: "이런 질문은 바로 답해 드릴 수 있어요",
  },

  failed: {
    title: "이번 질문에는 답을 드리지 못했어요",
    retry: "표현을 바꾸거나 지표·지역·기간을 넣어 다시 물어봐 주세요.",
  },

  // The stream itself broke (server down, timeout, bad input)
  streamError: {
    title: "답변을 끝까지 드리지 못했어요",
    retry: "다시 시도",
    exhausted:
      "잠시 후 다시 시도해 주세요. 계속되면 조금 뒤에 다시 물어봐 주세요.",
    dropped: "답변 서버와 연결이 끊겼어요.",
    server: (status: number) =>
      `답변 서버에 잠깐 문제가 생겼어요 (오류 ${status}).`,
    processing: "답을 만드는 중에 문제가 생겼어요.",
    empty: "질문을 입력해 주세요.",
    tooLong: (max: number) => `질문은 ${max}자까지 입력할 수 있어요.`,
    unknown: "알 수 없는 문제가 생겼어요.",
  },

  serverOff: {
    title: "지금은 데모 모드라 새 질문에 답할 수 없어요",
    text: "지금은 데모 모드라 서버가 꺼져 있어요.\n아래 추천 질문을 누르면 미리 받아 둔 실제 답변을 보여 드릴게요.",
    close: "닫기",
  },

  // ── Under an answer ────────────────────────────────────────────────────────────────────────────────────────────
  copyButton: {
    label: "답변 복사",
    idle: "복사",
    done: "복사했어요",
    failed: "복사하지 못했어요",
  },
  copyText: { source: "출처" },

  feedback: {
    ask: "이 답이 도움이 되었나요?",
    up: "도움이 됐어요",
    down: "아쉬워요",
    sent: (label: string) => `보낸 의견 · ${label}`,
    sentStatus: "의견을 보냈어요. 고마워요!",
    groupLabel: "의견 선택지",
    whatGood: "어떤 점이 좋았나요?",
    whatBad: "어떤 점이 아쉬웠나요?",
    optional: "(선택)",
    close: "의견 닫기",
    reasonLabel: "의견 내용",
    reasonRequired: "어떤 점인지 적어 주세요 (필수)",
    reasonOptional: "어떤 점인지 적어 주세요 (선택)",
    submit: "보내기",
    categories: {
      accurate_number: "수치가 정확해요",
      right_table: "원하는 표를 찾았어요",
      easy: "설명이 쉬워요",
      chart_helpful: "차트가 도움이 돼요",
      wrong_number: "수치가 틀려요",
      wrong_table: "다른 표를 찾았어요",
      hard: "이해하기 어려워요",
      other: "기타",
    },
    errors: {
      badChoice: "선택지를 다시 골라 주세요.",
      tooLong: (max: number) => `의견은 ${max}자까지 적을 수 있어요.`,
      otherNeedsReason: "기타를 고르셨다면 어떤 점인지 적어 주세요.",
      notChoice: (value: string) => `${value}에 없는 선택지예요`,
      gone: "이 답에는 더 이상 의견을 남길 수 없어요.",
      invalid: "의견 내용을 다시 확인해 주세요.",
      tooOften: "의견을 너무 자주 보내셨어요. 잠시 후 다시 보내 주세요.",
      network: "의견을 보내지 못했어요. 인터넷 연결을 확인해 주세요.",
    },
  },

  chart: {
    unavailable: "이 차트는 화면에 그릴 수 없어요.",
    value: "값",
    valueWithUnit: (unit: string) => `값 (${unit})`,
    columns: { target: "대상", name: "이름", value: "값" },
    data: "차트 값", // caption of the screen-reader table under each chart (T3-78)
    period: "기간",
  },

  // ── Conversations ─────────────────────────────────────────────────────────────────────────────────────────────
  list: {
    title: "대화 목록",
    sub: {
      member: "카카오 계정에 저장된 대화",
      guest: "이 탭에 저장된 비회원 대화",
    },
    search: {
      member: "대화 제목으로 찾기",
      guest: "대화 제목이나 내용으로 찾기",
    },
    newChat: "새 대화",
    loading: "대화 목록을 불러오고 있어요…",
    searching: "대화를 찾고 있어요…",
    empty: {
      none: "아직 저장된 대화가 없어요. 새 대화에서 궁금한 통계를 물어보세요.",
      noMatchSoFar: "지금까지 불러온 대화에는 맞는 대화가 없어요.",
      noMatch: "찾으시는 대화가 없어요.",
    },
    meta: (day: string, n: number) => `${day} · 질문 ${n}개`,
    delete: "삭제",
    deleted: "대화를 삭제했어요.",
    loadMore: "이전 대화 더 보기",
    loadingMore: "불러오는 중…",
    moreFailed: "더 불러오지 못했어요. 다시 시도해 주세요.",
  },

  history: {
    days: { today: "오늘", yesterday: "어제", week: "지난 7일", older: "이전" },
  },

  deleteChat: {
    title: "이 대화를 삭제할까요?",
    text: (title: string, member: boolean) =>
      `‘${title}’ 대화를 ${member ? "계정에서" : "이 탭에서"} 지워요. 삭제하면 되돌릴 수 없어요.`,
    cancel: "취소",
    confirm: "삭제",
    failed: (status: number | null) =>
      `삭제하지 못했어요${status ? ` (오류 ${status})` : ""}. 잠시 후 다시 시도해 주세요.`,
  },

  saved: {
    loading: { title: "대화", sub: "저장된 대화를 불러오고 있어요" },
    notFound: "대화를 찾을 수 없어요",
    guestMissing: {
      title: "이 탭에 저장된 대화가 아니에요",
      text: "로그인하지 않고 나눈 대화는 질문한 탭에만 저장돼요. 삭제했거나 탭을 닫았거나 다른 기기에서 나눈 대화일 수 있어요. 로그인하면 어느 기기에서나 볼 수 있어요.",
    },
    memberMissing: {
      title: "계정에 없는 대화예요",
      text: "삭제했거나 90일 보관 기간이 지난 대화일 수 있어요.",
    },
    readFailed: "대화를 불러오지 못했어요",
    retryLater: (message: string) => `${message}. 잠시 후 다시 시도해 주세요.`,
    newChat: "새 대화 시작하기",
    unrestorable: "이 답은 저장 형식이 달라 다시 보여 드릴 수 없어요.",
  },

  read: {
    offline: "대화 서버에 연결하지 못했어요",
    badChat: "대화 형식을 읽지 못했어요",
    badList: "대화 목록 형식을 읽지 못했어요",
    server: (status: number | null) =>
      `대화 서버에 문제가 생겼어요 (오류 ${status})`,
  },

  // ── Navigation & search ───────────────────────────────────────────────────────────────────────────────────────
  nav: {
    main: "주 메뉴",
    newChat: "새 대화",
    chats: "대화 목록",
    more: "기타",
    settings: "설정",
    open: "메뉴 열기",
    close: "메뉴 닫기",
    menu: "메뉴",
    sidebarOpen: "사이드 메뉴 펼치기",
    sidebarClose: "사이드 메뉴 접기",
    login: "로그인",
    skip: "본문 바로가기",
  },

  // Screen-reader only text (T3-78): turn headings and the one-line notice when an answer arrives
  a11y: {
    question: (n: number) => `질문 ${n}`,
    answer: (n: number) => `답변 ${n}`,
    arrived: "답변이 도착했어요.",
    partArrived: "일부만 답한 답변이 도착했어요.",
    clarify: "조건을 하나 더 여쭤봐요.",
    progress: "답변 진행",
    pageSearch: "검색 결과 화면 검색",
  },

  search: {
    title: "검색 결과",
    sub: "대화와 통계표를 함께 찾아요",
    subFor: (q: string) => `‘${q}’ 검색 결과`,
    box: "대화·통계표 검색",
    open: "대화·통계표 검색 열기",
    placeholder: "대화나 통계표를 찾아보세요",
    label: "검색어",
    clear: "지우기",
    submit: "검색",
    tabs: {
      label: "검색 결과 종류",
      all: "전체",
      convs: "내 대화",
      tables: "통계표",
    },
    none: (q: string) => `‘${q}’에 대한 결과가 없어요`,
    noneHint: "검색어를 바꿔 보시거나, 궁금한 내용을 바로 물어보세요.",
    askInstead: (q: string) => `‘${q}’ 바로 물어보기`,
    convs: "내 대화",
    noConvs: "맞는 대화가 없어요.",
    tables: "KOSIS 통계표",
    finding: "통계표를 찾고 있어요…",
    noTables: "맞는 통계표가 없어요.",
    openTable: "KOSIS에서 원표 보기",
    period: (p: string) => `수록 기간 ${p}`,
    askTable: "이 표로 물어보기",
    failed: "통계표 검색에 실패했어요.",
    failedWith: (m: string) => `통계표 검색에 실패했어요 (${m})`,
    badResponse: "검색 결과 형식을 읽지 못했어요",
    server: (status: number | string) =>
      `검색 서버에 문제가 생겼어요 (${status})`,
    offline: "연결 실패",
  },

  // ── Account ───────────────────────────────────────────────────────────────────────────────────────────────────
  account: {
    kakaoLogin: "카카오로 로그인",
    editProfile: "개인정보 수정",
    logout: "로그아웃",
    menu: "계정 메뉴",
    kakaoAccount: (email?: string | null) =>
      `카카오 계정${email ? ` · ${email}` : ""}`,
    myChats: "내 대화 목록",
    authNotice: (message: string) => `${message} 질문은 계속하실 수 있어요.`,
    prompts: {
      ANY_DEVICE: "로그인하면 어느 기기에서나 대화를 이어 볼 수 있어요.",
      GUEST_TAB:
        "지금 대화는 이 탭에만 저장돼요. 로그인하면 어느 기기에서나 대화를 이어 볼 수 있어요.",
      SETTINGS:
        "개인정보와 이용 설정은 카카오로 로그인한 회원만 관리할 수 있어요.",
    },
    meBad: "로그인 정보를 읽지 못했어요.",
    meFailed: (status: number | null) =>
      `로그인 정보를 확인하지 못했어요 (오류 ${status}).`,
    logoutFailed: (status: number | null) =>
      `로그아웃하지 못했어요${status ? ` (오류 ${status})` : ""}. 잠시 후 다시 시도해 주세요.`,
    withdrawFailed: (status: number | null) =>
      `탈퇴를 처리하지 못했어요${status ? ` (오류 ${status})` : ""}. 계정과 대화는 그대로 남아 있어요.`,
    saveFailed: (status: number | null) =>
      `저장하지 못했어요${status ? ` (오류 ${status})` : ""}. 잠시 후 다시 시도해 주세요.`,
  },

  login: {
    title: "카카오 계정으로 로그인",
    lead: "로그인하면 대화 기록을 어느 기기에서나 볼 수 있어요.",
    notes: [
      "비회원으로 나눈 대화는 로그인 후 계정으로 옮겨지지 않아요.",
      "계정에 저장된 대화는 마지막으로 이어 물은 날부터 90일(설정에서 30일로 바꿀 수 있어요) 동안 보관돼요.",
    ],
    guest: "비회원으로 계속하기",
    failedTitle: "카카오 로그인을 마치지 못했어요",
    failedText:
      "로그인이 끝나지 않았거나 동의가 취소됐어요. 다시 시도하시거나 비회원으로 계속 이용하실 수 있어요.",
    guestShort: "비회원으로 계속",
    retry: "다시 시도",
  },

  logout: {
    confirm: "로그아웃할까요?",
    text: "계정에 저장된 대화는 다시 로그인하면 그대로 볼 수 있어요.",
    cancel: "취소",
    action: "로그아웃",
    done: "로그아웃했어요",
    again: "다시 로그인",
  },

  withdraw: {
    title: "회원 탈퇴",
    text: "탈퇴하면 아래 정보가 바로 삭제되고 되돌릴 수 없어요.",
    chats: "저장된 대화",
    count: {
      loading: "확인 중",
      failed: "확인하지 못함",
      n: (n: number, more: boolean) => `${n}${more ? "개 이상" : "개"}`,
    },
    feedback: "답변 의견 기록",
    allDeleted: "모두 삭제",
    loginInfo: "로그인 정보",
    provider: "카카오 계정",
    kakaoNote:
      "카카오 쪽 앱 연결은 자동으로 끊기지 않아요. 카카오 계정 관리의 ‘연결된 서비스’에서 해제하실 수 있어요.",
    agree: "안내를 확인했고, 모든 대화 기록 삭제에 동의해요.",
    cancel: "취소",
    action: "탈퇴하기",
    doneTitle: "회원 탈퇴가 완료됐어요",
    doneText: [
      "계정과 저장된 대화, 의견 기록을 모두 삭제했어요.",
      "그동안 KOSIS 통계 AI를 이용해 주셔서 고마워요.",
    ] as const,
    home: "처음으로",
  },

  settings: {
    title: "개인정보 수정",
    sub: "카카오 로그인 계정의 프로필과 이용 설정을 관리해요",
    loginRequired: "로그인이 필요해요",
    kakao: {
      title: "연결된 계정",
      desc: "카카오에서 받아 온 정보는 여기서 바꿀 수 없어요. 카카오 계정 설정에서 바꿔 주세요.",
      name: "카카오",
      connected: "연결됨",
      manage: "카카오 계정 관리",
      nickname: "카카오 닉네임",
      email: "이메일",
      noEmail: "카카오에서 받지 않음",
    },
    profile: {
      title: "프로필",
      desc: "서비스 안에서 보이는 이름과 프로필 색이에요. 카카오 계정 정보에는 영향을 주지 않아요.",
      name: "표시 이름",
      nameRequired: "표시 이름을 입력해 주세요.",
      resetName: (nickname: string) =>
        `카카오 닉네임(${nickname})으로 되돌리기`,
      color: "프로필 색상",
      colorLabel: (name: string) => `${name} 색상`,
      colors: {
        blue: "파랑",
        green: "초록",
        amber: "노랑",
        rose: "분홍",
        slate: "회색",
      },
      saved: "저장했어요",
      cancel: "취소",
      save: "변경 사항 저장",
    },
    history: {
      title: "대화 기록",
      desc: "계정에 저장된 대화는 마지막으로 이어 물은 날부터 최대 90일 보관돼요.",
      save: "대화 기록 저장",
      saveOn: "대화가 계정에 저장돼 어느 기기에서나 볼 수 있어요.",
      saveOff: "새 대화는 저장하지 않아요. 기존 대화는 그대로 남아요.",
      auto: "자동 삭제",
      autoHint: "정한 기간이 지난 대화를 하루 한 번 자동으로 삭제해요.",
      days: (d: number) => `${d}일 후 삭제`,
    },
    session: {
      title: "로그인",
      logout: "이 기기에서 로그아웃",
      hint: "다시 로그인하면 저장된 대화를 그대로 볼 수 있어요.",
    },
    withdraw: {
      title: "회원 탈퇴",
      desc: "계정과 저장된 대화, 의견 기록이 바로 삭제되고 되돌릴 수 없어요.",
    },
  },

  ui: { close: "닫기" },
} as const;
