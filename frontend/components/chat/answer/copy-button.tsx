"use client";

import { Check, Copy } from "@/components/icons";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { COPY } from "@/lib/copy";

// 복사: puts the answer text on the clipboard. onCopied fires only when the browser took it (copy_answer event).
// "복사됨" stays until the next click (no timer: AGENTS.md).
export function CopyButton({ text, onCopied }: { text: string; onCopied?: () => void }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setState("copied");
      onCopied?.();
    } catch {
      setState("failed"); // no clipboard permission (e.g. an insecure origin)
    }
  }
  return (
    <Button variant="ghost" size="sm" onClick={copy} aria-label={COPY.copyButton.label}>
      {state === "copied" ? <Check /> : <Copy />}
      {state === "copied" ? COPY.copyButton.done : state === "failed" ? COPY.copyButton.failed : COPY.copyButton.idle}
    </Button>
  );
}
