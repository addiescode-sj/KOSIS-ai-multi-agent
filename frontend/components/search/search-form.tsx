"use client";

import { Search as SearchIcon, X } from "lucide-react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { COPY } from "@/lib/copy";

// The big search box; a new query is a new `/search?q=` URL (the server prefetches its tables).
export function SearchForm({ q }: { q: string }) {
  const router = useRouter();
  const submit = (v: string) => router.push(v ? `/search?q=${encodeURIComponent(v)}` : "/search");
  return (
    <form
      role="search"
      onSubmit={(e) => { e.preventDefault(); submit(new FormData(e.currentTarget).get("q")?.toString().trim() ?? ""); }}
      className="flex items-center gap-3 rounded-2xl border border-line bg-surface px-4 py-2 shadow-[0_8px_30px_rgba(17,24,39,0.05)] focus-within:border-brand-500"
    >
      <SearchIcon size={20} className="text-mute" />
      <input name="q" key={q} defaultValue={q} aria-label={COPY.search.label} className="h-11 flex-1 text-[16px] outline-none" placeholder={COPY.search.placeholder} />
      {q && <button type="button" onClick={() => submit("")} className="cursor-pointer rounded-md p-1 text-mute hover:bg-surface-2" aria-label={COPY.search.clear}><X size={16} /></button>}
      <Button type="submit">{COPY.search.submit}</Button>
    </form>
  );
}
