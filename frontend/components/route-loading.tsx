import { COPY } from "@/lib/copy";

// The loading state of a whole route segment: every app/**/loading.tsx and every page-level Suspense fallback
// (AGENTS.md "라우트 세그먼트"). A soft brand glow spreading from the center (.route-glow, globals.css), quieter
// than the in-screen DotLoader; it fades in late so a quick page change shows nothing at all.
export function RouteLoading() {
  return (
    <div role="status" className="route-glow min-h-dvh">
      <span className="sr-only">{COPY.app.loading}</span>
    </div>
  );
}
