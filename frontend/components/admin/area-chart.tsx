"use client";

import { useId } from "react";
import { cn } from "cn";

import { RowsTable } from "@/components/chat/rows-table";
import { count, tickIndexes } from "@/lib/admin/format";

const W = 600;
const H = 200;

// A filled line over dashed guides with the last point marked (mockup AreaChart). Pure SVG, scaled to the width.
export function AreaChart({ data, labels, height = 200 }: { data: number[]; labels?: string[]; height?: number }) {
  const gradient = useId();
  const max = Math.max(...data) * 1.15 || 1;
  const pts = data.map((v, i) => [data.length > 1 ? (i / (data.length - 1)) * W : W / 2, H - (v / max) * H] as const);
  const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ");
  const last = pts[pts.length - 1];
  return (
    <div>
      {/* T3-78: the drawing has no text of its own; screen readers get each point as a row */}
      {labels && (
        <div className="sr-only"><RowsTable columns={["날짜", "값"]} rows={data.map((v, i) => [labels[i] ?? "", count(v)])} /></div>
      )}
      <div className="relative" style={{ height }} aria-hidden>
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible" aria-hidden>
          <defs>
            <linearGradient id={gradient} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#3b74f6" stopOpacity=".22" />
              <stop offset="1" stopColor="#3b74f6" stopOpacity="0" />
            </linearGradient>
          </defs>
          {[0.25, 0.5, 0.75].map((g) => (
            <line key={g} x1="0" x2={W} y1={H * g} y2={H * g} stroke="#e3e8f0" strokeDasharray="4 4" vectorEffect="non-scaling-stroke" />
          ))}
          <path d={`${line} L${W},${H} L0,${H} Z`} fill={`url(#${gradient})`} />
          <path d={line} fill="none" stroke="#2257e8" strokeWidth="2" vectorEffect="non-scaling-stroke" />
        </svg>
        {last && (
          <div
            className="absolute size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-brand-600 bg-surface"
            style={{ left: `${(last[0] / W) * 100}%`, top: `${(last[1] / H) * 100}%` }}
          />
        )}
      </div>
      {labels && (
        // Only a few dates, each under its own point (the first and last kept inside the card)
        <div className="relative mt-3 h-4 text-xs whitespace-nowrap text-mute">
          {tickIndexes(labels.length).map((i, k, all) => (
            <span
              key={i}
              className={cn("absolute", k === 0 ? "left-0" : k === all.length - 1 ? "right-0" : "-translate-x-1/2")}
              style={k === 0 || k === all.length - 1 ? undefined : { left: `${(pts[i][0] / W) * 100}%` }}
            >
              {labels[i]}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
