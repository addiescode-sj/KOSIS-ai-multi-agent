import { COPY } from "@/lib/copy";
import type { Reading } from "@/lib/chat/answer";

import { Label } from "./label";

// What phase 1 is reading now (T3-105): the table names and the conditions read in the question, one entry per
// reading event (readings in lib/chat/answer). Plain neutral text and hairline chips, no glow. Not a live region: the
// card's status line already says what is going on, and the source comes with the result.
export function ReadingLines({ entries }: { entries: Reading[] }) {
  if (!entries.length) return null;
  return (
    <div className="space-y-3">
      {entries.map((r, i) => (
        <div key={i} className="space-y-1.5">
          <Label>{r.retry ? COPY.generating.reading.retry : COPY.generating.reading.label}</Label>
          {r.tables.length > 0 && <p className="text-[14px] leading-snug">{r.tables.join(", ")}</p>}
          {r.chips.length > 0 && (
            <ul className="flex flex-wrap gap-1.5" aria-label={COPY.generating.reading.label}>
              {r.chips.map((c) => (
                <li key={c} className="rounded-full border border-line px-2.5 py-0.5 text-[12px] text-sub">{c}</li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </div>
  );
}
