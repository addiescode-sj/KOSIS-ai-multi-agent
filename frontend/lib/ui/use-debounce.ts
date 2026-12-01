"use client";

import { useEffect, useState } from "react";

export const DEBOUNCE_MS = 250;

// `value`, but only once it has stopped changing for `ms`: a search box filters (or requests) per pause in
// typing, not per keystroke or Hangul jamo. Compare it with `value` to know a search is still waiting.
export function useDebounce<T>(value: T, ms = DEBOUNCE_MS): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}
