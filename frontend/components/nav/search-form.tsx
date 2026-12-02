"use client";

import { Search } from "@/components/icons";
import { useRouter } from "next/navigation";
import { cn } from "cn";

import { useLit } from "@/lib/ui/use-lit";
import { COPY } from "@/lib/copy";

// The 대화·통계표 search box: goes to /search?q=… (the header's on wide screens, the mobile drawer's below 768px).
// onClose (header only, HeaderSearch): Escape, or focus leaving an empty box, folds it back to the icon.
export function SearchForm({ query, className, onSearch, onClose }: {
  query?: string; className?: string; onSearch?: () => void; onClose?: (byKey: boolean) => void;
}) {
  const router = useRouter();
  const lit = useLit();
  return (
    <form
      role="search"
      aria-label={COPY.search.box}
      onPointerMove={lit.onPointerMove}
      className={cn("lit h-10 items-center gap-2 rounded-xl px-3 text-sm text-mute focus-within:text-accent-fg", className)}
      onKeyDown={(e) => { if (e.key === "Escape") onClose?.(true); }}
      onBlur={(e) => {
        const box = e.currentTarget;
        if (!box.contains(e.relatedTarget) && !new FormData(box).get("q")?.toString().trim()) onClose?.(false);
      }}
      onSubmit={(e) => {
        e.preventDefault();
        const q = new FormData(e.currentTarget).get("q")?.toString().trim();
        if (!q) return;
        onSearch?.();
        router.push(`/search?q=${encodeURIComponent(q)}`);
      }}
    >
      <Search size={16} />
      <input
        name="q"
        key={query}
        defaultValue={query}
        autoFocus={!!onClose}
        onChange={lit.typing}
        placeholder={COPY.search.box}
        aria-label={COPY.search.box}
        className="w-full bg-transparent text-ink outline-none placeholder:text-mute"
      />
    </form>
  );
}
