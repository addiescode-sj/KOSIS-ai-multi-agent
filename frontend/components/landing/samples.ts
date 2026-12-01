// The landing page's example data points (T3-75). Not computed: the strings are the values of the KOSIS table below
// as published (checked against data/values/101_DT_1B81A23.parquet, 전국 2023: 출생아수 230028, 합계출산율 0.721),
// shown as they are. Both come from one table, so one source line (KOSIS / 조사명 / 통계표명 + 원표 보기) serves both.
export const SOURCE = {
  text: "KOSIS / 인구동향조사 / 시군구/출생아수, 합계출산율",
  url: "https://kosis.kr/statHtml/statHtml.do?orgId=101&tblId=DT_1B81A23",
};

export const SAMPLES = [
  { id: "fertility", tab: "01 / 합계출산율", title: "2023년 합계출산율", value: "0.721", unit: "명" },
  { id: "births", tab: "02 / 출생아 수", title: "2023년 출생아 수", value: "230,028", unit: "명" },
] as const;

export type Sample = (typeof SAMPLES)[number];
