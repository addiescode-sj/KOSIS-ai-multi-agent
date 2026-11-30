"use client";

import { useEffect, useState, type PointerEvent } from "react";

type Marked = Pick<Element, "setAttribute" | "removeAttribute">;

export const TYPING_HOLD_MS = 900;

// Marks an element [data-typing] while keys arrive and clears it `hold` ms after the last one. The attribute is
// written on the DOM node directly so a keystroke never re-renders the composer.
export function typingPulse(hold = TYPING_HOLD_MS) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  return {
    pulse(el: Marked | null) {
      if (!el) return;
      el.setAttribute("data-typing", "");
      clearTimeout(timer);
      timer = setTimeout(() => el.removeAttribute("data-typing"), hold);
    },
    cancel() {
      clearTimeout(timer);
    },
  };
}

// The .lit surface's two inputs (globals.css): the pointer position for the light pool and the typing state for the
// running ring. Put onPointerMove on the .lit element and call typing(e) from an input inside it.
export function useLit() {
  const [pulse] = useState(() => typingPulse());
  useEffect(() => () => pulse.cancel(), [pulse]);
  return {
    typing(e: { currentTarget: Element }) {
      pulse.pulse(e.currentTarget.closest(".lit"));
    },
    onPointerMove(e: PointerEvent<HTMLElement>) {
      const r = e.currentTarget.getBoundingClientRect();
      e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
      e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
    },
  };
}
