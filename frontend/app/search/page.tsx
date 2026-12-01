import { dehydrate, HydrationBoundary } from "@tanstack/react-query";
import { connection } from "next/server";
import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";
import { SearchResults } from "@/components/search/search-results";
import { makeQueryClient } from "@/lib/query/client";
import { searchTables } from "@/lib/search/search-tables.server";
import { tablesQuery } from "@/lib/search/tables";

// A development screen (POST /dev/tools/search_tables, api.md 8장). Hybrid: the shell is prerendered (fallback
// below); per request the server starts the table search without waiting for it and hands the pending query to the
// browser, which picks it up with useSuspenseQuery.
export default function Page({ searchParams }: PageProps<"/search">) {
  return (
    <Suspense fallback={<RouteLoading />}>
      {searchParams.then(({ q }) => <SearchData q={(typeof q === "string" ? q : "").trim()} />)}
    </Suspense>
  );
}

async function SearchData({ q }: { q: string }) {
  // QueryClient and dehydrate() read the current time: request time only, never in the prerendered shell
  await connection();
  const queryClient = makeQueryClient(); // dehydrates pending queries too
  if (q) void queryClient.prefetchQuery({ ...tablesQuery(q), queryFn: () => searchTables(q) }); // not awaited
  return (
    <HydrationBoundary state={dehydrate(queryClient)}>
      <SearchResults q={q} />
    </HydrationBoundary>
  );
}
