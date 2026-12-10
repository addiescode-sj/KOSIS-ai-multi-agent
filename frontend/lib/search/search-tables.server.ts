import "server-only";

import { cacheLife } from "next/cache";

import { SERVER_OFF } from "../backend/errors.ts";
import { request } from "../backend/request.ts";

import { SearchRequest, SearchOutput } from "./schemas.ts";
import type { TablesResult } from "./tables.ts";
import { COPY } from "@/lib/copy";

// POST /dev/tools/search_tables (phase 2 search; a development endpoint, api.md 8장) from the server: the search
// page prefetch and the /api/tables proxy. Cached per question for a few minutes, so a repeat search does not run
// the reranker LLM again. A failure is returned as a value, never thrown: an error thrown inside "use cache" is
// redacted in production ("An error occurred in the Server Components render…"), so its message would be lost.
// A failure is cached for seconds only, so the next visit asks again.
export async function searchTables(question: string): Promise<TablesResult> {
  "use cache";
  try {
    // Read per call: a module-level constant would be fixed at build time in the standalone image
    const backend = process.env.BACKEND_URL ?? "http://localhost:8000";
    const res = await request(`${backend}/dev/tools/search_tables`, {
      method: "POST", body: { question }, bodySchema: SearchRequest, responseSchema: SearchOutput,
    });
    if (res.ok) {
      cacheLife("minutes");
      return { ok: true, out: res.data };
    }
    cacheLife("seconds");
    if (res.code === "network") return { ok: false, message: SERVER_OFF }; // demo branch: the backend is off
    return {
      ok: false,
      message: res.code === "bad_response" ? COPY.search.badResponse : COPY.search.server(res.status ?? COPY.search.offline),
    };
  } catch (e) {
    cacheLife("seconds");
    return { ok: false, message: e instanceof Error && e.message ? e.message : COPY.search.failed };
  }
}
