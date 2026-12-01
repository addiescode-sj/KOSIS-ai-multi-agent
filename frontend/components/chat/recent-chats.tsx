"use client";

import Link from "next/link";

import { formatDay } from "@/lib/chat/history";
import { useChatList } from "@/lib/chat/use-chat-list";
import { COPY } from "@/lib/copy";

const RECENT_MAX = 5;

const pad = (n: number) => String(n).padStart(2, "0");

// The home's latest conversations (member: GET /chat, guest: this tab), newest first; nothing until there are some.
// Drawn like a blueprint ledger: a dimension line over the list, numbered rows on a ruler, and each row's
// measurements (questions, day) in mono at the end of a dotted leader.
export function RecentChats() {
  const items = useChatList().items.slice(0, RECENT_MAX);
  if (!items.length) return null;
  return (
    <nav aria-label={COPY.home.recent} className="mt-12">
      <div aria-hidden className="mb-3 flex items-center gap-3 font-mono text-[11px] tracking-widest text-mute uppercase">
        <span>{COPY.home.recent}</span>
        {/* dimension line: end ticks on a hairline */}
        <span className="relative h-px flex-1 bg-brand-300/60 before:absolute before:-top-1 before:left-0 before:h-2.5 before:w-px before:bg-brand-300 after:absolute after:-top-1 after:right-0 after:h-2.5 after:w-px after:bg-brand-300" />
      </div>
      <ol className="border-l border-brand-300/60">
        {items.map((c, i) => (
          <li key={c.id} className="relative before:absolute before:top-1/2 before:left-0 before:h-px before:w-2 before:bg-brand-300">
            <Link href={`/chat/${c.id}`}
              className="group ml-3 flex items-center gap-3 rounded-md py-2 pr-3 pl-1 text-[14px] text-sub hover:text-ink focus-visible:outline-2 focus-visible:outline-brand-fg">
              <span aria-hidden className="font-mono text-[11px] text-mute group-hover:text-accent-fg">{pad(i + 1)}</span>
              <span className="min-w-0 truncate">{c.title}</span>
              {/* dotted leader to the row's measurements */}
              <span aria-hidden className="min-w-6 flex-1 translate-y-1 border-b border-dotted border-line" />
              <span className="shrink-0 font-mono text-[11px] text-mute tabular-nums">
                Q{c.questions} · {formatDay(c.updatedAt)}
              </span>
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  );
}
