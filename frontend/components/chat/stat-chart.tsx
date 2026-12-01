"use client";

import { useMemo } from "react";
import {
  Bar, BarChart, CartesianGrid, LabelList, Legend, Line, LineChart, Pie, PieChart, Rectangle, ResponsiveContainer,
  Sector, Tooltip, XAxis, YAxis, type BarShapeProps, type PieSectorShapeProps, type TooltipContentProps,
} from "recharts";

import { chartRows, toChartView } from "@/lib/chat/chart";
import type { ChartView, Point } from "@/types/chart";
import { COPY } from "@/lib/copy";

import { RowsTable } from "./rows-table";

// Draws ChatResult.chart (phase 1 ChartSpec data, KOS-202: no Vega-Lite) with Recharts through lib/chat/chart.ts. Bar
// heights, points and slices are the backend's values; labels and tooltips are its display strings as they are.
const HIGHLIGHT = "#2257e8"; // brand-600
const OTHER = "#bfd3fe"; // brand-200
const SERIES = ["#2257e8", "#93b4fd", "#1b45c4", "#3b74f6", "#dbe7fe"];
const AXIS = { stroke: "#e3e8f0", tick: { fill: "#636b7c", fontSize: 12 }, tickLine: false } as const;

type Datum = Point & { mark: string }; // mark: the label shown on the chart ("" when not highlighted)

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

const colored = (props: BarShapeProps) => (
  <Rectangle {...props} fill={(props.payload as Datum).highlight ? HIGHLIGHT : OTHER} radius={4} />
);

function HorizontalBars({ points }: { points: Point[] }) {
  return (
    <ResponsiveContainer width="100%" height={points.length * 34 + 24}>
      <BarChart accessibilityLayer={false} data={data(points, true)} layout="vertical" margin={{ top: 4, right: 72, bottom: 4, left: 4 }}>
        <XAxis type="number" hide />
        <YAxis type="category" dataKey="label" width={96} {...AXIS} axisLine={false} />
        <Tooltip content={PointTooltip} cursor={{ fill: "#eef2f8" }} />
        <Bar dataKey="value" shape={colored} isAnimationActive={false} barSize={18}>
          <LabelList dataKey="mark" position="right" fill="#4b5565" fontSize={12} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function ColumnBars({ points, labelAll = false }: { points: Point[]; labelAll?: boolean }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart accessibilityLayer={false} data={data(points, labelAll)} margin={{ top: 20, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke="#e3e8f0" strokeDasharray="4 4" />
        <XAxis dataKey="label" {...AXIS} interval={points.length > 12 ? "preserveStartEnd" : 0} />
        <YAxis {...AXIS} axisLine={false} width={56} />
        <Tooltip content={PointTooltip} cursor={{ fill: "#eef2f8" }} />
        <Bar dataKey="value" shape={colored} isAnimationActive={false} maxBarSize={48}>
          <LabelList dataKey="mark" position="top" fill="#4b5565" fontSize={12} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

function PeriodLine({ points }: { points: Point[] }) {
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart accessibilityLayer={false} data={data(points)} margin={{ top: 24, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke="#e3e8f0" strokeDasharray="4 4" />
        <XAxis dataKey="label" {...AXIS} />
        <YAxis {...AXIS} axisLine={false} width={56} domain={["auto", "auto"]} />
        <Tooltip content={PointTooltip} />
        <Line
          dataKey="value"
          stroke={OTHER}
          strokeWidth={2}
          isAnimationActive={false}
          dot={(props) => {
            const d = props.payload as Datum;
            return <circle key={props.index} cx={props.cx} cy={props.cy} r={d.highlight ? 5 : 3.5} fill={d.highlight ? HIGHLIGHT : "#93b4fd"} />;
          }}
        >
          <LabelList dataKey="mark" position="top" fill="#0f172a" fontSize={12} fontWeight={600} />
        </Line>
      </LineChart>
    </ResponsiveContainer>
  );
}

function Donut({ points }: { points: Point[] }) {
  const colors = points.map((p, i) => (p.highlight ? SERIES[i % SERIES.length] : OTHER));
  return (
    <div className="flex flex-wrap items-center gap-6">
      <div className="size-48" aria-hidden>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart accessibilityLayer={false}>
            <Pie
              data={data(points)}
              dataKey="value"
              nameKey="label"
              innerRadius={50}
              outerRadius={88}
              stroke="#ffffff"
              isAnimationActive={false}
              rootTabIndex={-1}
              shape={(props: PieSectorShapeProps) => <Sector {...props} fill={colors[props.index ?? 0]} />}
            />
            <Tooltip content={PointTooltip} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="space-y-1.5 text-[13px]">
        {points.map((p, i) => (
          <li key={p.label} className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-sm" style={{ background: colors[i] }} />
            <span className="text-sub">{p.label}</span>
            <span className="font-medium">{p.display}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Grid({ kind, periods, series }: { kind: "grouped_bar" | "multi_line" | "stacked_bar"; periods: string[]; series: { name: string; points: (Point | null)[] }[] }) {
  // Recharts wants one object per period: {label, <series>: value, "<series>__표시": display}
  const rows = periods.map((label, i) => ({
    label,
    ...Object.fromEntries(series.flatMap((s) => [[s.name, s.points[i]?.value ?? null], [`${s.name}__표시`, s.points[i]?.display ?? ""]])),
  }));
  const common = (
    <>
      <CartesianGrid vertical={false} stroke="#e3e8f0" strokeDasharray="4 4" />
      <XAxis dataKey="label" {...AXIS} />
      <YAxis {...AXIS} axisLine={false} width={56}
        domain={kind === "multi_line" ? ["auto", "auto"] : kind === "stacked_bar" ? [0, 100] : [0, "auto"]} />
      <Tooltip content={GridTooltip} cursor={{ fill: "#eef2f8" }} />
      {/* the series order of the data (Recharts sorts the legend by name by default) */}
      <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, color: "#4b5565" }}
        itemSorter={(item) => series.findIndex((s) => s.name === item.dataKey)} />
    </>
  );
  return (
    <ResponsiveContainer width="100%" height={240}>
      {kind === "stacked_bar" ? (
        // composition change (T3-02): one 100% bar per period, the part (highlight color) under its rest
        <BarChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          {common}
          {series.map((s, i) => (
            <Bar key={s.name} dataKey={s.name} stackId="share" fill={i === 0 ? HIGHLIGHT : OTHER} isAnimationActive={false} maxBarSize={56}>
              <LabelList dataKey={`${s.name}__표시`} position="center" fill={i === 0 ? "#fff" : "#0f172a"} fontSize={12} />
            </Bar>
          ))}
        </BarChart>
      ) : kind === "grouped_bar" ? (
        <BarChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          {common}
          {series.map((s, i) => <Bar key={s.name} dataKey={s.name} fill={SERIES[i % SERIES.length]} radius={[4, 4, 0, 0]} isAnimationActive={false} maxBarSize={36} />)}
        </BarChart>
      ) : (
        <LineChart accessibilityLayer={false} data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
          {common}
          {series.map((s, i) => <Line key={s.name} dataKey={s.name} stroke={SERIES[i % SERIES.length]} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} connectNulls={false} />)}
        </LineChart>
      )}
    </ResponsiveContainer>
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
