"use client";

import { ArrowUp, Square } from "@/components/icons";
import { useEffect, useRef, useState } from "react";

import { QUESTION_MAX } from "@/lib/chat/schemas";
import { useLit } from "@/lib/ui/use-lit";
import { COPY } from "@/lib/copy";

// Sticky question box under the conversation (prototype Composer). Enter sends, Shift+Enter breaks the line.
// disabled (T3-73): offline, the question cannot go out; typing stays possible.
// focusOnMount (T3-78): the home's box is gone after the first question, so the focus moves here instead of the page.
export function Composer({ busy, disabled = false, onSend, onStop, placeholder = COPY.composer.placeholder as string, focusOnMount = false }: {
  busy: boolean;
  disabled?: boolean;
  onSend: (text: string) => void;
  onStop: () => void;
  placeholder?: string;
  focusOnMount?: boolean;
}) {
  const [text, setText] = useState("");
  const lit = useLit();
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (focusOnMount) box.current?.focus({ preventScroll: true }); // the answer scroll stays in charge
  }, [focusOnMount]);
  function submit() {
    if (!text.trim() || busy || disabled) return;
    onSend(text.trim());
    setText("");
  }
  return (
    // no fill of its own: a solid canvas fade would show as a box over the blueprint grid; the glass form is enough
    <div className="sticky bottom-0 pt-6 pb-2">
      {/* .lit: the edge lights on focus and runs faster while typing (T3-71) */}
      <form
        onPointerMove={lit.onPointerMove}
        className="lit group flex w-full items-end gap-2 rounded-3xl p-2 pl-4 shadow-elev-2"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <textarea
          ref={box}
          rows={1}
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            lit.typing(e);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder={placeholder}
          aria-label={COPY.composer.label}
          maxLength={QUESTION_MAX}
          className="min-h-10 flex-1 resize-none bg-transparent py-2.5 text-[15px] outline-none placeholder:text-mute"
        />
        {busy ? (
          <button type="button" onClick={onStop} aria-label={COPY.composer.stop}
            className="flex size-10 cursor-pointer items-center justify-center rounded-xl border border-line bg-surface-2 text-sub transition-shadow hover:border-brand-fg hover:text-ink hover:shadow-glow-sm">
            <Square size={16} />
          </button>
        ) : (
          <button type="submit" disabled={!text.trim() || disabled} aria-label={COPY.composer.send}
            className="flex size-10 cursor-pointer items-center justify-center rounded-xl bg-brand-600 text-white transition-shadow duration-500 hover:shadow-glow-sm active:bg-brand-700 group-data-typing:shadow-glow-lg disabled:cursor-default disabled:opacity-40 disabled:shadow-none">
            <ArrowUp size={18} />
          </button>
        )}
      </form>
    </div>
  );
}
