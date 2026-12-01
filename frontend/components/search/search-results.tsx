"use client";

import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { matchConversations } from "@/lib/chat/conversations";
import { useConversations } from "@/lib/chat/use-conversations";

import { LoadedResults } from "./loaded-results";
import { ResultsView } from "./results-view";
import { SearchForm } from "./search-form";
import { COPY } from "@/lib/copy";
import { PageWidth } from "@/lib/ui/page-layout";

// `/search?q=`: this browser's conversations that mention the words, and the KOSIS tables phase 2 search finds.
// The shell and the conversations render at once; the tables stream in under the Suspense boundary.
export function SearchResults({ q }: { q: string }) {
  const list = useConversations();
  const convs = q ? matchConversations(list, q) : [];
  return (
    <AppShell title={COPY.search.title} sub={q ? COPY.search.subFor(q) : COPY.search.sub} query={q} width={PageWidth.WIDE}>
      <div className="space-y-6">
        <SearchForm q={q} />
        {q && (
          <Suspense key={q} fallback={<ResultsView q={q} convs={convs} tables={undefined} />}>
            <LoadedResults q={q} convs={convs} />
          </Suspense>
        )}
      </div>
    </AppShell>
  );
}
