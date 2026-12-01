import { cn } from "cn";

import { STEPS } from "@/lib/chat/answer";
import { COPY } from "@/lib/copy";

export function Steps({ done }: { done: number }) {
  return (
    // a progressbar (T3-78): a plain div's aria-label is not read out
    <div className="space-y-2" role="progressbar" aria-label={COPY.a11y.progress} aria-valuemin={0} aria-valuemax={STEPS.length}
      aria-valuenow={done} aria-valuetext={COPY.stepsLabel(done, STEPS.length)}>
      <div className="flex gap-1.5">
        {STEPS.map((s, i) => (
          <div key={s} className={cn("h-1.5 flex-1 rounded-full", i < done ? "bg-brand-500 shadow-[0_0_10px_rgba(59,116,246,0.6)]" : "bg-brand-100")} />
        ))}
      </div>
      <div className="flex gap-1.5 text-xs text-mute">
        {STEPS.map((s, i) => (
          <span key={s} className={cn("flex-1", i < done && "font-medium text-accent-fg")}>{s}</span>
        ))}
      </div>
    </div>
  );
}
