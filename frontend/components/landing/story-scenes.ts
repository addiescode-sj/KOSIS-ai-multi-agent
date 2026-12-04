// The three scroll-drawn plates of the landing story (T3-75, from the Blueprint concept). Every shape is a path so
// one stroke-draw (motion's pathLength) covers lines, polylines, circles and boxes alike. Decorative: the drawings
// are not charts of real values; the big outlined word is the only number and it is the table's string as is.
export type Stroke = { d: string; kind?: "fine" | "bold" | "fill" };
export type Scene = {
  counter: string;
  question: string;
  note: [string, string];
  word: { text: string; x: number };
  marks: [string, number, number][];
  strokes: Stroke[];
};

const circle = (cx: number, cy: number, r: number) => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0`;
const line = (points: string) => `M${points.trim().split(/\s+/).join("L")}`;

export const SCENES: Scene[] = [
  {
    counter: "01 / 03 — POPULATION",
    question: "2023년 합계출산율은 얼마였을까?",
    note: ["궁금한 문장 하나에서 출발해 ", "숫자의 근거까지 따라가요."],
    word: { text: "0.721", x: 80 },
    marks: [["2019", 111, 625], ["2023", 519, 625], ["SOURCE → KOSIS", 431, 567]],
    strokes: [
      { d: "M77 285H628M77 605H628", kind: "fine" },
      { d: "M91 365H617M91 453H617M91 541H617M155 335V557M257 335V557M359 335V557M461 335V557M563 335V557", kind: "fine" },
      { d: line("155,377 257,405 359,430 461,456 563,498"), kind: "bold" },
      { d: circle(155, 377, 8) },
      { d: circle(257, 405, 8) },
      { d: circle(359, 430, 8) },
      { d: circle(461, 456, 8) },
      { d: circle(563, 498, 9) },
      { d: "M563 498V575H627M155 377V321M257 405V321M359 430V321M461 456V321M563 498V321", kind: "fine" },
      { d: "M99 582H610m-511 -8v16m511 -16v16M99 582l16 -8m-16 8l16 8m495 -8l-16 -8m16 8l-16 8" },
    ],
  },
  {
    counter: "02 / 03 — TOURISM",
    question: "2024년 한국으로 이주한 외국인 수는?",
    note: ["통계표 이름을 몰라도 ", "질문으로 자료를 찾아가요."],
    word: { text: "VISIT", x: 69 },
    marks: [["INBOUND / 2024", 100, 622], ["TRACE / 02", 495, 622]],
    strokes: [
      { d: "M66 288H633M66 603H633", kind: "fine" },
      { d: circle(360, 449, 139) },
      { d: circle(360, 449, 96), kind: "fine" },
      { d: circle(360, 449, 47), kind: "fine" },
      { d: "M120 491C220 390 293 393 360 449S526 515 603 384", kind: "bold" },
      { d: "M137 532C251 433 290 427 360 449S534 560 611 422", kind: "fine" },
      { d: "M504 350l79 -37 -18 26 42 18 -7 17 -51 -6 -24 42 -13 -3 12 -51 -48 13z" },
      { d: "M98 555H605m-507 -9v18m507 -9v18M113 348h127m-127 -7v14m127 -7v14M495 469h126m-126 -7v14m126 -7v14" },
      { d: circle(165, 475, 6) },
      { d: circle(360, 449, 8) },
      { d: circle(571, 428, 6) },
    ],
  },
  {
    counter: "03 / 03 — SOCIETY",
    question: "서울의 65세 이상 인구 비율은?",
    note: ["지역과 연령 조건을 짚어 ", "필요한 수치를 확인해요."],
    word: { text: "65+", x: 100 },
    marks: [["SEOUL / AGE 65+", 108, 623], ["TRACE / 03", 495, 623]],
    strokes: [
      { d: "M66 288H633M66 603H633", kind: "fine" },
      { d: "M118 553H604M118 344V553M214 344V553M310 344V553M406 344V553M502 344V553M598 344V553", kind: "fine" },
      { d: "M143 508H193V553H143zM239 478H289V553H239zM335 441H385V553H335zM431 404H481V553H431zM527 354H577V553H527z", kind: "fill" },
      { d: line("168,508 264,478 360,441 456,404 552,354"), kind: "bold" },
      { d: circle(168, 508, 6) },
      { d: circle(264, 478, 6) },
      { d: circle(360, 441, 6) },
      { d: circle(456, 404, 6) },
      { d: circle(552, 354, 8) },
      { d: "M118 579H604m-486 -8v16m486 -8v16M118 579l15 -8m-15 8l15 8m471 -8l-15 -8m15 8l-15 8" },
    ],
  },
];
