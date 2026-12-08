"use client";

import { useId, useMemo } from "react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Legend, Line, LineChart, Pie, PieChart, RechartsThemeProvider, ResponsiveContainer,
  Tooltip, usePlotArea, XAxis, YAxis, type RechartsFill, type TooltipContentProps,
} from "recharts";

import { chartRows, toChartView } from "@/lib/chat/chart";
import type { ChartView, Point } from "@/types/chart";
import { COPY } from "@/lib/copy";

import { barTheme, C, HATCHES, hatchOf, lineDot, lineTheme, seriesKey, solidOf, TICK } from "./chart-theme";
import { RowsTable } from "./rows-table";

// Draws ChatResult.chart (phase 1 ChartSpec data, KOS-202: no Vega-Lite) with Recharts through lib/chat/chart.ts. Bar
// heights, points and slices are the backend's values; labels and tooltips are its display strings as they are.
// The look is the blueprint theme (chart-theme.ts) through RechartsThemeProvider; only what depends on the data stays
// here: a non-highlighted point's hatch (a data entry fill), the plot frame, the donut's legend with its values.
const AXIS = {
  tick: TICK,
  tickSize: 4,
  tickFormatter: (v: unknown) => (typeof v === "number" ? v.toLocaleString("ko-KR") : String(v)),
} as const;
const LINE_CURSOR = { stroke: C.frame, strokeDasharray: "3 3" } as const;

// mark: the label shown on the chart ("" when not highlighted); fill/stroke: a data entry style (a hatched point)
type Datum = Point & { mark: string; fill?: RechartsFill | string; stroke?: string };

// T3-78: the drawing is hidden from screen readers (Recharts' keyboard layer would be an unnamed "application" Tab
// stop per chart); they read the same labels and display strings from a table under the caption instead.
export function StatChart({ spec }: { spec: unknown }) {
  const view = useMemo(() => toChartView(spec), [spec]);
  const text = chartRows(view);
  const theme = view.kind === "line" || view.kind === "multi_line" ? lineTheme : barTheme;
  return (
    <figure className="space-y-3">
      {(view.title || ("unitTitle" in view && view.unitTitle)) && (
        <figcaption className="flex items-baseline justify-between gap-3">
          <span className="text-sm font-semibold text-ink">{view.title}</span>
          {"unitTitle" in view && view.unitTitle && <span className="text-xs text-mute">{view.unitTitle}</span>}
        </figcaption>
      )}
      <RechartsThemeProvider value={theme}>
        {text ? (
          <>
            <div aria-hidden><Body view={view} /></div>
            <div className="sr-only"><RowsTable columns={text.columns} rows={text.rows} caption={view.title || COPY.chart.data} /></div>
          </>
        ) : <Body view={view} />}
      </RechartsThemeProvider>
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

// single-series bars: the highlighted bars keep the theme's solid fill, the others are hatched
const hatchedUnlessHighlighted = (points: Point[], labelAll = false): Datum[] =>
  data(points, labelAll).map((d) => (d.highlight ? d : { ...d, fill: HATCHES[0], stroke: C.edge }));

// The frame around the plot area (CartesianGrid draws only the lines at the ticks; the theme has no frame)
function PlotFrame() {
  const a = usePlotArea();
  return a ? <rect x={a.x} y={a.y} width={a.width} height={a.height} fill="none" stroke={C.frame} pointerEvents="none" /> : null;
}

function HorizontalBars({ points }: { points: Point[] }) {
  return (
    <ResponsiveContainer width="100%" height={points.length * 34 + 24}>
      <BarChart accessibilityLayer={false} data={hatchedUnlessHighlighted(points, true)} layout="vertical" margin={{ top: 4, right: 8, bottom: 4, left: 4 }}>
        <CartesianGrid horizontal={false} />
        {/* room inside the frame for the value label after the longest bar */}
        <XAxis type="number" hide domain={[0, (max: number) => max * 1.3]} />
        <YAxis type="category" dataKey="label" width={96} {...AXIS} />
        <Tooltip content={PointTooltip} />
        <Bar dataKey="value" isAnimationActive={false} barSize={18}>
          <LabelList dataKey="mark" position="right" />
        </Bar>
        <PlotFrame />
      </BarChart>
    </ResponsiveContainer>
  );
}

function ColumnBars({ points, labelAll = false }: { points: Point[]; labelAll?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart accessibilityLayer={false} data={hatchedUnlessHighlighted(points, labelAll)} margin={{ top: 20, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid />
        <XAxis dataKey="label" {...AXIS} interval={points.length > 12 ? "preserveStartEnd" : 0} />
        <YAxis {...AXIS} width={64} />
        <Tooltip content={PointTooltip} />
        <Bar dataKey="value" isAnimationActive={false} maxBarSize={48}>
          <LabelList dataKey="mark" position="top" />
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
        <CartesianGrid />
        <XAxis dataKey="label" {...AXIS} padding={{ left: 24, right: 24 }} />
        <YAxis {...AXIS} width={64} domain={["auto", "auto"]} padding={{ top: 16, bottom: 16 }} />
        <Tooltip content={PointTooltip} cursor={LINE_CURSOR} />
        <Line
          dataKey="value"
          isAnimationActive={false}
          // a highlighted point is a larger filled dot (data-dependent, so drawn here)
          dot={(props) => {
            const d = props.payload as Datum;
            return <circle key={props.index} cx={props.cx} cy={props.cy} r={d.highlight ? 5 : 3.5}
              fill={d.highlight ? C.solid : "#ffffff"} stroke={C.solid} strokeWidth={1.5} />;
          }}
        >
          <LabelList dataKey="mark" position="top" offset={10} />
        </Line>
        <PlotFrame />
      </LineChart>
    </ResponsiveContainer>
  );
}

function Donut({ points }: { points: Point[] }) {
  // the highlighted slices take the next solid tone, every other slice the next hatch
  let lit = 0;
  let other = 0;
  const fills = points.map((p) => (p.highlight ? solidOf(lit++) : hatchOf(other++)));
  const rows = data(points).map((d, i) => ({ ...d, fill: fills[i], stroke: C.edge }));
  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="size-48" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart accessibilityLayer={false}>
            <Pie data={rows} dataKey="value" nameKey="label" innerRadius={50} outerRadius={88} isAnimationActive={false} rootTabIndex={-1} />
            <Tooltip content={PointTooltip} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      {/* an HTML legend: it shows each slice's display value next to its name */}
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

function Grid({ kind, periods, series }: { kind: "grouped_bar" | "multi_line" | "stacked_bar"; periods: string[]; series: { name: string; points: (Point | null)[] }[] }) {
  // Recharts wants one object per period: {label, s00: value, "s00__표시": display, …}. The keys are in series order
  // (the theme picks styles by sorted dataKey); each series' name goes on its graphical item for the legend/tooltip.
  const rows = periods.map((label, i) => ({
    label,
    ...Object.fromEntries(series.flatMap((s, k) => [[seriesKey(k), s.points[i]?.value ?? null], [`${seriesKey(k)}__표시`, s.points[i]?.display ?? ""]])),
  }));
  const common = (
    <>
      <CartesianGrid />
      <XAxis dataKey="label" {...AXIS} padding={kind === "multi_line" ? { left: 24, right: 24 } : undefined} />
      <YAxis {...AXIS} width={64} padding={kind === "multi_line" ? { top: 16, bottom: 16 } : undefined}
        domain={kind === "multi_line" ? ["auto", "auto"] : kind === "stacked_bar" ? [0, 100] : [0, "auto"]} />
      <Tooltip content={GridTooltip} cursor={kind === "multi_line" ? LINE_CURSOR : undefined} />
      <Legend iconType={kind === "multi_line" ? "plainline" : "square"} iconSize={kind === "multi_line" ? 18 : 10} itemSorter="dataKey" />
      <PlotFrame />
    </>
  );
  return (
    <ResponsiveContainer width="100%" height={250}>
      {kind === "stacked_bar" ? (
        // composition change (T3-02): one 100% bar per period, the part (solid) under its rest (hatched)
        <BarChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          {common}
          {series.map((s, i) => (
            <Bar key={s.name} dataKey={seriesKey(i)} name={s.name} stackId="share" isAnimationActive={false} maxBarSize={56}>
              {/* the part's label sits on the solid fill: white, no tag */}
              <LabelList dataKey={`${seriesKey(i)}__표시`} position="center" {...(i === 0 ? { fill: "#ffffff", background: false } : {})} />
            </Bar>
          ))}
        </BarChart>
      ) : kind === "grouped_bar" ? (
        <BarChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          {common}
          {series.map((s, i) => <Bar key={s.name} dataKey={seriesKey(i)} name={s.name} isAnimationActive={false} maxBarSize={36} />)}
        </BarChart>
      ) : (
        <LineChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          {common}
          {series.map((s, i) => <Line key={s.name} dataKey={seriesKey(i)} name={s.name} dot={lineDot(i)} isAnimationActive={false} connectNulls={false} />)}
        </LineChart>
      )}
    </ResponsiveContainer>
  );
}

// A legend square in a slice's fill: a hatch draws its own pattern definition (the chart's ids are private)
function Swatch({ fill }: { fill: RechartsFill | string }) {
  const id = useId();
  const Def = typeof fill === "string" ? null : fill.definition;
  return (
    <svg aria-hidden width={11} height={11} className="shrink-0">
      {Def && typeof fill !== "string" && <defs><Def id={id} color={fill.color} bounds={{ width: 10, height: 10 }} /></defs>}
      <rect x={0.5} y={0.5} width={10} height={10} fill={Def ? `url(#${id})` : (fill as string)} stroke={C.edge} />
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
  return <TooltipBox title={String(label)} lines={payload.map((p) => [String(p.name ?? p.dataKey), String(row[`${String(p.dataKey)}__표시`] ?? "")])} />;
}
