"use client";

import { WifiOff, X } from "@/components/icons";
import { useEffect, useState } from "react";

import { SERVER_OFF, SERVER_OFF_EVENT, SERVER_OFF_HEADER } from "@/lib/backend/errors";
import { COPY } from "@/lib/copy";

// Demo branch: one page-wide alert whenever a call needed the backend and it was off. The route handlers mark those
// answers with SERVER_OFF_HEADER (lib/backend/errors.ts); a page load that hit it (the login link) comes back with
// ?x-server-off=1; a failure that came from a server-side prefetch sends SERVER_OFF_EVENT (server-off-signal.tsx).
// ponytail: wraps window.fetch once instead of touching every query/mutation; remove with the demo branch.
export function ServerOffAlert() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(SERVER_OFF_EVENT, show);
    const url = new URL(window.location.href);
    if (url.searchParams.has(SERVER_OFF_HEADER)) {
      url.searchParams.delete(SERVER_OFF_HEADER);
      window.history.replaceState(null, "", url);
      window.dispatchEvent(new Event(SERVER_OFF_EVENT));
    }
    const original = window.fetch;
    window.fetch = async (...args) => {
      const res = await original(...args);
      if (res.headers.has(SERVER_OFF_HEADER)) setOpen(true);
      return res;
    };
    return () => {
      window.fetch = original;
      window.removeEventListener(SERVER_OFF_EVENT, show);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(() => setOpen(false), 5000);
    return () => clearTimeout(timer);
  }, [open]);

  if (!open) return null;
  return (
    <div role="alert" className="fixed inset-x-0 top-4 z-50 flex justify-center px-4">
      <div className="flex items-center gap-3 rounded-xl bg-deep px-4 py-3 text-sm text-white shadow-lg">
        <WifiOff size={18} className="shrink-0" />
        <span>{SERVER_OFF}</span>
        <button type="button" aria-label={COPY.serverOff.close} onClick={() => setOpen(false)} className="opacity-70 hover:opacity-100">
          <X size={16} />
        </button>
      </div>
    </div>
  );
}
