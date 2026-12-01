"use client";

import { Search } from "@/components/icons";
import { useRouter } from "next/navigation";
import { cn } from "cn";

import { useLit } from "@/lib/ui/use-lit";
import { COPY } from "@/lib/copy";

// The 대화·통계표 search box: goes to /search?q=… (the header's on wide screens, the mobile drawer's below 768px).
export function SearchForm({ query, className, onSearch }: { query?: string; className?: string; onSearch?: () => void }) {
  const router = useRouter();
  const lit = useLit();
  return (
    <form
      role="search"
      onPointerMove={lit.onPointerMove}
      className={cn("lit h-10 items-center gap-2 rounded-xl px-3 text-sm text-mute focus-within:text-accent-fg", className)}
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
        onChange={lit.typing}
        placeholder={COPY.search.box}
        aria-label={COPY.search.box}
        className="w-full bg-transparent text-ink outline-none placeholder:text-mute"
      />
    </form>
  );
}
