import { CircleCheck, CircleSlash } from "@/components/icons";

import { displayText } from "@/lib/chat/answer";
import type { ChatResult } from "@/lib/chat/schemas";

import { RevealText } from "@/components/motion/reveal-text";

import { LazyStatChart } from "./lazy-stat-chart";
import { COPY } from "@/lib/copy";

// A multi-question turn where some sub-answers were refused or need a condition.
export function Partial({ result, live = false }: { result: ChatResult; live?: boolean }) {
  const subs = result.sub_results ?? [];
  const ok = subs.filter((s) => s.outcome === "answered");
  const rest = subs.filter((s) => s.outcome !== "answered");
  return (
    <>
      <p className="text-xs text-mute">{COPY.partial.count(subs.length, ok.length)}</p>
      <div className="space-y-3 border-t border-line pt-5">
        <p className="flex items-center gap-2 text-sm font-semibold text-success"><CircleCheck size={16} />{COPY.partial.answered}</p>
        {ok.map((s) => <p key={s.question} className="text-[15px] leading-relaxed whitespace-pre-wrap"><RevealText text={displayText(s.text)} live={live} /></p>)}
        {result.chart && <LazyStatChart spec={result.chart} />}
      </div>
      <div className="space-y-1.5 rounded-xl border border-dashed border-warning/40 bg-warning-wash p-4">
        <p className="flex items-center gap-2 text-sm font-semibold text-warning"><CircleSlash size={16} />{COPY.partial.missed}</p>
        {rest.map((s) => <p key={s.question} className="text-[13px] whitespace-pre-wrap text-warning">{displayText(s.text)}</p>)}
      </div>
    </>
  );
}
