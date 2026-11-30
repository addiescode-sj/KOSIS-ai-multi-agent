"use client";

import { useEffect } from "react";

import { SERVER_OFF_EVENT } from "@/lib/backend/errors";

// Demo branch: opens the page-wide alert for a server-off failure that reached the page without a browser fetch
// (a server-side prefetch, e.g. the table search on /search).
export function ServerOffSignal() {
  useEffect(() => {
    window.dispatchEvent(new Event(SERVER_OFF_EVENT));
  }, []);
  return null;
}
