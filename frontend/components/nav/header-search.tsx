"use client";

import { Search } from "@/components/icons";
import { useState } from "react";

import { COPY } from "@/lib/copy";

import { SearchForm } from "./search-form";

// The header's search (lg and up): only the icon until it is pressed, then the box. It stays open on /search (query).
// Escape hands focus back to the icon; a click elsewhere leaves it where it went.
export function HeaderSearch({ query }: { query?: string }) {
  const [open, setOpen] = useState(!!query);
  const [refocus, setRefocus] = useState(false);
  if (open) {
    return (
      <SearchForm query={query} className="hidden w-72 animate-in fade-in slide-in-from-right-4 duration-200 motion-reduce:animate-none lg:flex"
        onClose={(byKey) => { setRefocus(byKey); setOpen(false); }} />
    );
  }
  return (
    <button type="button" onClick={() => setOpen(true)} autoFocus={refocus} aria-label={COPY.search.open} title={COPY.search.open}
      className="hidden size-10 shrink-0 items-center justify-center rounded-lg text-accent-fg hover:bg-brand-50 hover:text-brand-700 focus-visible:ring-4 focus-visible:ring-brand-fg/70 focus-visible:outline-none lg:flex">
      <Search size={20} />
    </button>
  );
}
