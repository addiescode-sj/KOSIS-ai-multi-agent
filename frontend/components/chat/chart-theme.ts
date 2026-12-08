import { pattern, type RechartsFill, type RechartsTheme } from "recharts";

type GraphicalItemStyle = RechartsTheme["graphicalItems"][number];
type LabelTheme = NonNullable<GraphicalItemStyle["label"]>;

// The blueprint chart theme (T3-78) for RechartsThemeProvider: a framed plot on a full light-blue grid, outlined
// bars with the first series solid and the others hatched, a second line dashed in ink, labels on white tags.
// Recharts picks a graphicalItems entry by the SORTED dataKey, so multi-series charts key their series s00, s01, …
// in data order (seriesKey). Bars and lines need different second entries, hence two themes over one base.
export const C = {
  ink: "#0f172a",
  sub: "#4b5565",
  mute: "#636b7c",
  solid: "#2257e8", // brand-600
  edge: "#3b74f6", // brand-500: bar outlines, hatch lines
  frame: "#93b4fd", // brand-300: plot frame, axes
  grid: "#dbe7fe", // brand-100
  wash: "#f5f8ff", // hatch ground
  cursor: "rgba(59, 116, 246, 0.06)",
} as const;

const hatch = (rotation: number, path: string | string[]): RechartsFill => ({
  color: C.wash,
  definition: pattern({ width: 4, height: 4, rotation, path, strokeWidth: 0.8, color: C.edge, opacity: 1 }),
});

// fills after the solid one: backslash, slash, crosshatch (2nd, 3rd, 4th … series, or the non-highlighted points)
export const HATCHES: readonly RechartsFill[] = [
  hatch(45, "M0 2H4"),
  hatch(-45, "M0 2H4"),
  hatch(45, ["M0 2H4", "M2 0V4"]),
];
export const hatchOf = (n: number) => HATCHES[n % HATCHES.length];

// solid fills for several highlighted parts side by side (donut slices), so adjacent ones differ in tone and not
// only by the thin edge: --primary, --secondary-foreground, --muted-foreground
export const SOLIDS = [C.solid, C.ink, C.sub] as const;
export const solidOf = (n: number) => SOLIDS[n % SOLIDS.length];

// series key in data order, so the sorted-dataKey palette follows the series order (up to 100 series)
export const seriesKey = (i: number) => `s${String(i).padStart(2, "0")}`;

// data labels: bold ink on a white tag, readable over grid lines and hatching
const LABEL: LabelTheme = {
  style: { fill: C.ink, fontSize: 12, fontWeight: 600 },
  background: { fill: "#ffffff", rx: 2, padding: { x: 3, y: 1 } },
};

const base: Omit<RechartsTheme, "graphicalItems"> = {
  typography: { fontSize: 12, fill: C.mute, color: C.mute },
  pageBackground: "#ffffff",
  axis: { stroke: C.frame },
  grid: { stroke: C.grid },
  cursor: { fill: C.cursor, stroke: C.frame, strokeDasharray: "3 3" },
  legend: { wrapperStyle: { fontSize: 12 }, labelStyle: { color: C.sub } },
};

const bar = (fill: string | RechartsFill): GraphicalItemStyle => ({ fill, stroke: C.edge, strokeWidth: 1, label: LABEL });

export const barTheme: RechartsTheme = { ...base, graphicalItems: [bar(C.solid), ...HATCHES.map(bar)] };

// lines: solid blue, dashed ink, dotted blue, dash-dot grey
const LINES = [
  { stroke: C.solid, dash: undefined, dot: "#ffffff" },
  { stroke: C.ink, dash: "6 4", dot: C.ink },
  { stroke: C.edge, dash: "2 3", dot: "#ffffff" },
  { stroke: C.sub, dash: "10 3 2 3", dot: C.sub },
] as const;

export const lineTheme: RechartsTheme = {
  ...base,
  graphicalItems: LINES.map((l) => ({ stroke: l.stroke, strokeWidth: 2, strokeDasharray: l.dash, label: LABEL })),
};

// A line's point marker: the theme colors the line but not the dot's fill (open on the 1st/3rd line, filled on the
// 2nd/4th); undashed, so a dashed line still has round dots.
export const lineDot = (i: number) => ({ r: 3.5, fill: LINES[i % LINES.length].dot, strokeWidth: 1.5, strokeDasharray: "" });

// Axis tick text: the theme's axis color paints the tick labels too, so they are set back to the muted text color
export const TICK = { fill: C.mute, fontSize: 12 } as const;
