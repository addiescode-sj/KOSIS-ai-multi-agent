"use client";

import { useId, useMemo } from "react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, Pie, PieChart, Rectangle, ResponsiveContainer,
  Sector, Tooltip, usePlotArea, XAxis, YAxis, type BarShapeProps, type PieSectorShapeProps, type TooltipContentProps,
} from "recharts";

import { chartRows, toChartView } from "@/lib/chat/chart";
import type { ChartView, Point } from "@/types/chart";
import { COPY } from "@/lib/copy";

import { RowsTable } from "./rows-table";

// Draws ChatResult.chart (phase 1 ChartSpec data, KOS-202: no Vega-Lite) with Recharts through lib/chat/chart.ts. Bar
// heights, points and slices are the backend's values; labels and tooltips are its display strings as they are.
// Blueprint look (T3-78): a framed plot on a full grid, square bars outlined in blue, the highlighted / first series
// solid and the others hatched (a different hatch per slice), a second line dashed in ink, labels with a white halo.
const C = {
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
const HATCHES = ["back", "hatch", "cross"] as const; // fills for the 2nd, 3rd, 4th … series / slice
const AXIS = {
  stroke: C.frame,
  tick: { fill: C.mute, fontSize: 12 },
  tickLine: { stroke: C.frame },
  tickSize: 4,
  tickFormatter: (v: unknown) => (typeof v === "number" ? v.toLocaleString("ko-KR") : String(v)),
} as const;
// a white halo so a label stays readable over grid lines and hatching
const LABEL = { fill: C.ink, fontSize: 12, fontWeight: 600, stroke: "#ffffff", strokeWidth: 3, paintOrder: "stroke" } as const;

type Datum = Point & { mark: string }; // mark: the label shown on the chart ("" when not highlighted)
type Fill = string; // a color or url(#pattern)

// T3-78: the drawing is hidden from screen readers (Recharts' keyboard layer would be an unnamed "application" Tab
// stop per chart); they read the same labels and display strings from a table under the caption instead.
export function StatChart({ spec }: { spec: unknown }) {
  const view = useMemo(() => toChartView(spec), [spec]);
  const text = chartRows(view);
  return (
    <figure className="space-y-3">
      {(view.title || ("unitTitle" in view && view.unitTitle)) && (
        <figcaption className="flex items-baseline justify-between gap-3">
          <span className="text-sm font-semibold text-ink">{view.title}</span>
          {"unitTitle" in view && view.unitTitle && <span className="text-xs text-mute">{view.unitTitle}</span>}
        </figcaption>
      )}
      {text ? (
        <>
          <div aria-hidden><Body view={view} /></div>
          <div className="sr-only"><RowsTable columns={text.columns} rows={text.rows} caption={view.title || COPY.chart.data} /></div>
        </>
      ) : <Body view={view} />}
    </figure>
  );
}

function Body({ view }: { view: ChartView }) {
  switch (view.kind) {
    case "bar":
      return view.horizontal ? <HorizontalBars points={view.points} /> : <ColumnBars points={view.points} labelAll />;
    case "timeline":
      return <ColumnBars points={view.points} />;
    case "line":
      return <PeriodLine points={view.points} />;
    case "pie":
      return <Donut points={view.points} />;
    case "grouped_bar":
    case "multi_line":
    case "stacked_bar":
      return <Grid kind={view.kind} periods={view.periods} series={view.series} />;
    case "table":
      return (
        // a wide table scrolls sideways: focusable so a keyboard can scroll it (T3-78)
        <div tabIndex={0} role="region" aria-label={view.title || COPY.chart.data} className="overflow-x-auto rounded-xl border border-line">
          <RowsTable columns={view.columns} rows={view.rows} />
        </div>
      );
    case "none":
      return <p className="text-[13px] text-mute">{COPY.chart.unavailable}</p>;
  }
}

const data = (points: Point[], labelAll = false): Datum[] =>
  points.map((p) => ({ ...p, mark: labelAll || p.highlight ? p.display : "" }));

// The hatch patterns, one set per chart (ids from useId: several charts share a page). A legend swatch outside the
// chart's <svg> can still point at them (ids are document-wide).
function useHatches() {
  const id = useId().replace(/:/g, "");
  const fill = (n: number): Fill => `url(#${id}-${HATCHES[n % HATCHES.length]})`;
  const defs = (
    <defs>
      {HATCHES.map((h) => (
        <pattern key={h} id={`${id}-${h}`} width={4} height={4} patternUnits="userSpaceOnUse"
          patternTransform={h === "back" ? "rotate(-45)" : "rotate(45)"}>
          <rect width={4} height={4} fill={C.wash} />
          <line x1={0} y1={0} x2={0} y2={4} stroke={C.edge} strokeWidth={0.8} />
          {h === "cross" && <line x1={0} y1={0} x2={4} y2={0} stroke={C.edge} strokeWidth={0.8} />}
        </pattern>
      ))}
    </defs>
  );
  return { fill, defs };
}

// The frame around the plot area (CartesianGrid draws only the lines at the ticks)
function PlotFrame() {
  const a = usePlotArea();
  return a ? <rect x={a.x} y={a.y} width={a.width} height={a.height} fill="none" stroke={C.frame} pointerEvents="none" /> : null;
}

const GRID = <CartesianGrid stroke={C.grid} />;

function HorizontalBars({ points }: { points: Point[] }) {
  const { fill, defs } = useHatches();
  const shape = (props: BarShapeProps) => (
    <Rectangle {...props} fill={(props.payload as Datum).highlight ? C.solid : fill(0)} stroke={C.edge} strokeWidth={1} />
  );
  return (
    <ResponsiveContainer width="100%" height={points.length * 34 + 24}>
      <BarChart accessibilityLayer={false} data={data(points, true)} layout="vertical" margin={{ top: 4, right: 8, bottom: 4, left: 4 }}>
        {defs}
        <CartesianGrid stroke={C.grid} horizontal={false} />
        {/* room inside the frame for the value label after the longest bar */}
        <XAxis type="number" hide domain={[0, (max: number) => max * 1.3]} />
        <YAxis type="category" dataKey="label" width={96} {...AXIS} />
        <Tooltip content={PointTooltip} cursor={{ fill: C.cursor }} />
        <Bar dataKey="value" shape={shape} isAnimationActive={false} barSize={18}>
          <LabelList dataKey="mark" position="right" {...LABEL} />
        </Bar>
        <PlotFrame />
      </BarChart>
    </ResponsiveContainer>
  );
}

function ColumnBars({ points, labelAll = false }: { points: Point[]; labelAll?: boolean }) {
  const { fill, defs } = useHatches();
  const shape = (props: BarShapeProps) => (
    <Rectangle {...props} fill={(props.payload as Datum).highlight ? C.solid : fill(0)} stroke={C.edge} strokeWidth={1} />
  );
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart accessibilityLayer={false} data={data(points, labelAll)} margin={{ top: 20, right: 8, bottom: 0, left: 0 }}>
        {defs}
        {GRID}
        <XAxis dataKey="label" {...AXIS} interval={points.length > 12 ? "preserveStartEnd" : 0} />
        <YAxis {...AXIS} width={64} />
        <Tooltip content={PointTooltip} cursor={{ fill: C.cursor }} />
        <Bar dataKey="value" shape={shape} isAnimationActive={false} maxBarSize={48}>
          <LabelList dataKey="mark" position="top" {...LABEL} />
        </Bar>
        <PlotFrame />
      </BarChart>
    </ResponsiveContainer>
  );
}

function PeriodLine({ points }: { points: Point[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart accessibilityLayer={false} data={data(points)} margin={{ top: 24, right: 16, bottom: 0, left: 0 }}>
        {GRID}
        <XAxis dataKey="label" {...AXIS} padding={{ left: 24, right: 24 }} />
        <YAxis {...AXIS} width={64} domain={["auto", "auto"]} padding={{ top: 16, bottom: 16 }} />
        <Tooltip content={PointTooltip} cursor={{ stroke: C.frame, strokeDasharray: "3 3" }} />
        <Line
          dataKey="value"
          stroke={C.solid}
          strokeWidth={2}
          isAnimationActive={false}
          dot={(props) => {
            const d = props.payload as Datum;
            return <circle key={props.index} cx={props.cx} cy={props.cy} r={d.highlight ? 5 : 3.5}
              fill={d.highlight ? C.solid : "#ffffff"} stroke={C.solid} strokeWidth={1.5} />;
          }}
        >
          <LabelList dataKey="mark" position="top" offset={10} {...LABEL} />
        </Line>
        <PlotFrame />
      </LineChart>
    </ResponsiveContainer>
  );
}

function Donut({ points }: { points: Point[] }) {
  const { fill, defs } = useHatches();
  let other = 0;
  const fills = points.map((p) => (p.highlight ? C.solid : fill(other++)));
  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="size-48" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart accessibilityLayer={false}>
            {defs}
            <Pie
              data={data(points)}
              dataKey="value"
              nameKey="label"
              innerRadius={50}
              outerRadius={88}
              stroke={C.edge}
              strokeWidth={1}
              isAnimationActive={false}
              rootTabIndex={-1}
              shape={(props: PieSectorShapeProps) => <Sector {...props} fill={fills[props.index ?? 0]} />}
            />
            <Tooltip content={PointTooltip} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="space-y-1.5 text-[13px]">
        {points.map((p, i) => (
          <li key={p.label} className="flex items-center gap-2">
            <Swatch fill={fills[i]} />
            <span className="text-sub">{p.label}</span>
            <span className="font-medium">{p.display}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// A line series' look: the first solid blue with open dots, the second dashed ink with filled dots, then others
const LINES = [
  { stroke: C.solid, dash: undefined, dot: "#ffffff" },
  { stroke: C.ink, dash: "6 4", dot: C.ink },
  { stroke: C.edge, dash: "2 3", dot: "#ffffff" },
  { stroke: C.sub, dash: "10 3 2 3", dot: C.sub },
] as const;
const lineOf = (i: number) => LINES[i % LINES.length];

function Grid({ kind, periods, series }: { kind: "grouped_bar" | "multi_line" | "stacked_bar"; periods: string[]; series: { name: string; points: (Point | null)[] }[] }) {
  const { fill, defs } = useHatches();
  const barFill = (i: number): Fill => (i === 0 ? C.solid : fill(i - 1));
  // Recharts wants one object per period: {label, <series>: value, "<series>__표시": display}
  const rows = periods.map((label, i) => ({
    label,
    ...Object.fromEntries(series.flatMap((s) => [[s.name, s.points[i]?.value ?? null], [`${s.name}__표시`, s.points[i]?.display ?? ""]])),
  }));
  const common = (
    <>
      {defs}
      {GRID}
      <XAxis dataKey="label" {...AXIS} padding={kind === "multi_line" ? { left: 24, right: 24 } : undefined} />
      <YAxis {...AXIS} width={64} padding={kind === "multi_line" ? { top: 16, bottom: 16 } : undefined}
        domain={kind === "multi_line" ? ["auto", "auto"] : kind === "stacked_bar" ? [0, 100] : [0, "auto"]} />
      <Tooltip content={GridTooltip} cursor={kind === "multi_line" ? { stroke: C.frame, strokeDasharray: "3 3" } : { fill: C.cursor }} />
    </>
  );
  return (
    <div>
      <ResponsiveContainer width="100%" height={220}>
        {kind === "stacked_bar" ? (
          // composition change (T3-02): one 100% bar per period, the part (solid) under its rest (hatched)
          <BarChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            {common}
            {series.map((s, i) => (
              <Bar key={s.name} dataKey={s.name} stackId="share" fill={barFill(i)} stroke={C.edge} strokeWidth={1} isAnimationActive={false} maxBarSize={56}>
                <LabelList dataKey={`${s.name}__표시`} position="center" {...(i === 0 ? { fill: "#ffffff", fontSize: 12, fontWeight: 600 } : LABEL)} />
              </Bar>
            ))}
            <PlotFrame />
          </BarChart>
        ) : kind === "grouped_bar" ? (
          <BarChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            {common}
            {series.map((s, i) => <Bar key={s.name} dataKey={s.name} fill={barFill(i)} stroke={C.edge} strokeWidth={1} isAnimationActive={false} maxBarSize={36} />)}
            <PlotFrame />
          </BarChart>
        ) : (
          <LineChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
            {common}
            {series.map((s, i) => {
              const l = lineOf(i);
              return <Line key={s.name} dataKey={s.name} stroke={l.stroke} strokeWidth={2} strokeDasharray={l.dash}
                dot={{ r: 3.5, fill: l.dot, stroke: l.stroke, strokeWidth: 1.5, strokeDasharray: "" }} isAnimationActive={false} connectNulls={false} />;
            })}
            <PlotFrame />
          </LineChart>
        )}
      </ResponsiveContainer>
      {/* the legend in the series order of the data, with the marks the chart draws (square / hatch / dashed line) */}
      <ul className="mt-2 flex flex-wrap justify-center gap-x-4 gap-y-1 text-xs text-sub">
        {series.map((s, i) => (
          <li key={s.name} className="flex items-center gap-1.5">
            {kind === "multi_line" ? <LineSwatch i={i} /> : <Swatch fill={barFill(i)} />}
            {s.name}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Swatch({ fill }: { fill: Fill }) {
  return (
    <svg aria-hidden width={11} height={11} className="shrink-0">
      <rect x={0.5} y={0.5} width={10} height={10} fill={fill} stroke={C.edge} />
    </svg>
  );
}

function LineSwatch({ i }: { i: number }) {
  const l = lineOf(i);
  return (
    <svg aria-hidden width={20} height={10} className="shrink-0">
      <line x1={0} y1={5} x2={20} y2={5} stroke={l.stroke} strokeWidth={2} strokeDasharray={l.dash} />
      <circle cx={10} cy={5} r={3} fill={l.dot} stroke={l.stroke} strokeWidth={1.5} />
    </svg>
  );
}

function TooltipBox({ title, lines }: { title: string; lines: [string, string][] }) {
  return (
    <div className="rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-sm">
      <p className="font-medium text-ink">{title}</p>
      {lines.map(([k, v]) => (
        <p key={k} className="mt-0.5 text-sub">{k && <span className="mr-1.5">{k}</span>}<span className="font-medium text-ink">{v}</span></p>
      ))}
    </div>
  );
}

function PointTooltip({ active, payload }: TooltipContentProps) {
  const d = active ? (payload?.[0]?.payload as Datum | undefined) : undefined;
  return d ? <TooltipBox title={d.label} lines={[["", d.display]]} /> : null;
}

function GridTooltip({ active, payload, label }: TooltipContentProps) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload as Record<string, unknown>;
  return <TooltipBox title={String(label)} lines={payload.map((p) => [String(p.dataKey), String(row[`${String(p.dataKey)}__표시`] ?? "")])} />;
}
