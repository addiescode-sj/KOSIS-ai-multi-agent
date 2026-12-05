import { cn } from "cn";

import { cardHeadlines, displayText, STEPS, unverifiedNotice } from "@/lib/chat/answer";
import type { ChatResult } from "@/lib/chat/schemas";
import { CountUp } from "@/components/motion/count-up";
import { RevealText } from "@/components/motion/reveal-text";

import { LazyStatChart } from "./lazy-stat-chart";
import { Label } from "./label";
import { Steps } from "./steps";
import { COPY } from "@/lib/copy";

export function Answered({ result, live = false }: { result: ChatResult; live?: boolean }) {
  const heads = cardHeadlines(result); // one per question: stacked when the turn asked several
  const caveats = result.stat_answer?.caveats ?? [];
  return (
    <>
      <Steps done={STEPS.length} />
      {(heads.length > 0 || result.chart) && (
        <div className={cn("grid gap-6 border-t border-line pt-6", heads.length > 0 && result.chart && "md:grid-cols-[220px_1fr]")}>
          {heads.length > 0 && (
            <div data-headline className="scroll-mt-28 space-y-5">
              {heads.map(({ label, head }, i) => (
                <div key={label ?? i}>
                  <Label>{label ?? COPY.result.headline}</Label>
                  <p className={cn("mt-1 leading-none font-bold tracking-tight", heads.length > 1 ? "text-[32px]" : "text-[40px]")}>
                    <CountUp target={head} live={live} />
                    {head.unit && <span className="ml-1 text-xl font-semibold text-sub">{head.unit}</span>}
                  </p>
                  {head.period && <p className="mt-2 text-xs text-mute">{COPY.result.period(head.period)}</p>}
                </div>
              ))}
            </div>
          )}
          {result.chart && <LazyStatChart spec={result.chart} />}
        </div>
      )}
      <div className="space-y-1 border-t border-line pt-5">
        <Label>{COPY.result.answer}</Label>
        <p className="text-[15px] leading-relaxed whitespace-pre-wrap"><RevealText text={displayText(result.answer)} live={live} /></p>
      </div>
      {unverifiedNotice(result) && (
        <div role="note" className="rounded-xl bg-warning-wash px-4 py-3 text-[13px] text-warning">
          <p className="font-semibold">{COPY.unverified.title}</p>
          <p className="mt-0.5">{COPY.unverified.text}</p>
        </div>
      )}
      {caveats.length > 0 && (
        <ul className="space-y-1 rounded-xl bg-warning-wash px-4 py-3 text-[13px] text-warning">
          {caveats.map((c) => <li key={c.kind + c.text}>· {c.text}</li>)}
        </ul>
      )}
    </>
  );
}
