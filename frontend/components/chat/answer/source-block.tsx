import { ExternalLink } from "@/components/icons";

import { citations } from "@/lib/chat/answer";
import { COPY } from "@/lib/copy";
import type { ChatResult } from "@/lib/chat/schemas";
import type { Citation } from "@/types/answer";

import { Label } from "./label";

// Every table the answer was made from, each with its 원표 보기 link. onOpen: a link was clicked (citation_click
// event); the link opens as usual either way.
export function SourceBlock({ result, onOpen }: { result: ChatResult; onOpen?: (c: Citation) => void }) {
  const list = citations(result);
  if (!list.length) return null;
  return (
    <div className="glass-inset rounded-xl px-4 py-3">
      <Label>{list.length > 1 ? COPY.result.sources(list.length) : COPY.result.source}</Label>
      <ul className="mt-1 divide-y divide-line">
        {list.map((c) => (
          <li key={c.key} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 py-1.5">
            <p className="min-w-0 flex-1 text-[13px] text-ink">{c.text}</p>
            {c.url && (
              <a href={c.url} target="_blank" rel="noreferrer" onClick={() => onOpen?.(c)}
                className="inline-flex shrink-0 items-center gap-1 text-[13px] font-medium text-brand-fg hover:underline">
                {COPY.result.openSource} <ExternalLink size={13} />
              </a>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
