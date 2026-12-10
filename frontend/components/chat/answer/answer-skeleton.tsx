import { cn } from "cn";

import { COPY } from "@/lib/copy";

import { Label } from "./label";

// A grey bar standing in for text that is not there yet: the hairline grey, no glow (DESIGN.md 1장 원칙 2). It pulses
// only when motion is allowed.
function Bar({ className }: { className: string }) {
  return <span className={cn("block rounded-md bg-line motion-safe:animate-pulse", className)} />;
}

// Where the answer will land, laid out like Answered and SourceBlock (T3-105): the 핵심 수치 slot (only once a table
// was computed, see numberSlot), the answer lines and the source. Bars only, never a number: the numbers come from
// the result. Hidden from screen readers; the card's status line says what is going on.
export function AnswerSkeleton({ number }: { number: boolean }) {
  return (
    <div aria-hidden className="space-y-5">
      {number && (
        <div className="border-t border-line pt-6">
          <Label>{COPY.result.headline}</Label>
          <Bar className="mt-1 h-10 w-36" />
          <Bar className="mt-2 h-3 w-24" />
        </div>
      )}
      <div className="space-y-2.5 border-t border-line pt-5">
        <Label>{COPY.result.answer}</Label>
        <Bar className="h-3.5 w-full" />
        <Bar className="h-3.5 w-3/4" />
      </div>
      <div className="glass-inset space-y-2 rounded-xl px-4 py-3">
        <Label>{COPY.result.source}</Label>
        <Bar className="h-3.5 w-1/2" />
      </div>
    </div>
  );
}
