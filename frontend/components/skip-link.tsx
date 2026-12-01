import { COPY } from "@/lib/copy";

// First Tab stop of a page (T3-78): jumps past the menu and header to <main id="main">. Hidden until focused.
export function SkipLink() {
  return (
    <a href="#main"
      className="sr-only rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60]">
      {COPY.nav.skip}
    </a>
  );
}
