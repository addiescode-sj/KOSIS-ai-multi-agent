import { z } from "zod";

import { persisted } from "../storage/persisted.ts";

// The way back from the operator screens (T3-89): the service's link keeps the screen it was pressed on, in this tab
// only, and "서비스로 돌아가기" uses it once. Entering by typing /admin leaves nothing to go back to: the start page.

export const SERVICE_HOME = "/main";
const KEEP_MS = 30 * 60_000;

const Back = z.object({ path: z.string(), at: z.number() }).nullable();

export const backStore = persisted<z.output<typeof Back>>("kosis.back.v1", Back, { area: "session", fallback: null });

/** A kept value as a path on this site outside /admin, else the start page. Parsed the way the browser will (a
 * backslash or a tab can turn a path into another site); a parsed path starting "//" would be one on the next read. */
export function safeBack(value: string, origin: string): string {
  if (!value) return SERVICE_HOME;
  let url: URL;
  try {
    url = new URL(value, origin);
  } catch {
    return SERVICE_HOME;
  }
  if (url.origin !== origin || url.pathname.startsWith("//") || url.pathname.startsWith("/admin")) return SERVICE_HOME;
  return url.pathname + url.search + url.hash;
}

/** Keep the current screen (called when the link is pressed). Side effects: writes sessionStorage. */
export function rememberBack(path: string, now: number): void {
  backStore.set({ path, at: now });
}

/** Where to go back to, once. Side effects: clears the kept value. */
export function takeBack(origin: string, now: number): string {
  const kept = backStore.get();
  backStore.reset();
  if (!kept || now < kept.at || now - kept.at > KEEP_MS) return SERVICE_HOME;
  return safeBack(kept.path, origin);
}
