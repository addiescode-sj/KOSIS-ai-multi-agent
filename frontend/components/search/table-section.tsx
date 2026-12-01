import { ArrowRight, ExternalLink, Loader2, Table2 } from "@/components/icons";

import { ServerOffSignal } from "@/components/demo/server-off-signal";
import { Card } from "@/components/ui/card";
import { SERVER_OFF } from "@/lib/backend/errors";
import { mergeTables, type TablesResult } from "@/lib/search/tables";

import { Highlight } from "./highlight";
import { COPY } from "@/lib/copy";

// KOSIS tables for q. `tables` undefined = still searching (the Suspense fallback).
export function TableSection({ tables, q, wide }: { tables: TablesResult | undefined; q: string; wide?: boolean }) {
  const list = tables?.ok ? mergeTables(tables.out) : [];
  return (
    <section>
      <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-sub"><Table2 size={16} />{COPY.search.tables} <span className="text-mute">{list.length}</span></h2>
      {!tables && <Card className="flex items-center gap-2 px-5 py-8 text-sm text-sub"><Loader2 size={16} className="animate-spin text-brand-fg" />{COPY.search.finding}</Card>}
      {tables && !tables.ok && tables.message === SERVER_OFF && <ServerOffSignal />}
      {tables && !tables.ok && <Card className="px-5 py-8 text-center text-sm text-danger">{tables.message}</Card>}
      {tables?.ok && !list.length && <Card className="px-5 py-8 text-center text-sm text-sub">{tables.out.refusal_text ?? COPY.search.noTables}</Card>}
      <div className={wide ? "grid gap-3 md:grid-cols-2" : "grid gap-3"}>
        {list.map((t) => (
          <Card key={t.key} className="p-4">
            <div className="flex items-start justify-between gap-3">
              <p className="text-[15px] leading-snug font-semibold"><Highlight text={t.table_name} q={q} /></p>
              <a href={t.url} target="_blank" rel="noreferrer" className="shrink-0 rounded-md p-1 text-mute hover:bg-surface-2 hover:text-brand-fg" aria-label={COPY.search.openTable}><ExternalLink size={15} /></a>
            </div>
            <p className="mt-1 text-xs text-mute">KOSIS / {t.survey_name} / {t.organization}</p>
            <p className="mt-0.5 text-xs text-mute">{COPY.search.period(t.period)}</p>
            <a href={`/main?q=${encodeURIComponent(t.table_name)}`} className="mt-3 inline-flex items-center gap-1 text-[13px] font-medium text-brand-fg hover:underline">
              {COPY.search.askTable} <ArrowRight size={13} />
            </a>
          </Card>
        ))}
      </div>
    </section>
  );
}
