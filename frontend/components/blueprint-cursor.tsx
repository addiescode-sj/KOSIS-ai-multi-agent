"use client";

import { useEffect, useRef } from "react";

const STEP = 40; // fine grid line spacing of .blueprint-ground (globals.css)

// Pointer "measuring" on the blueprint ground (T3-75): the grid lines nearest the mouse turn darker, the matching
// ticks on the header and sidebar rulers light up, and a soft pool of light with a darker grid follows the pointer. Writes CSS variables on the [data-blueprint] shell root in a rAF,
// no React state (DESIGN 7.2). It also keeps the sidebar ruler's origin on the grid's top edge while the page scrolls.
export function BlueprintCursor() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const main = ref.current?.parentElement;
    const root = main?.closest<HTMLElement>("[data-blueprint]");
    if (!main || !root) return;
    let frame = 0;
    let pointer: { x: number; y: number } | null = null;
    const paint = () => {
      frame = 0;
      const box = main.getBoundingClientRect();
      root.style.setProperty("--bp-oy", `${box.top}px`);
      if (!pointer) return root.removeAttribute("data-bp-active");
      const px = pointer.x - box.left;
      const py = pointer.y - box.top;
      const cx = Math.round(px / STEP) * STEP;
      const cy = Math.round(py / STEP) * STEP;
      root.style.setProperty("--bp-px", `${px}px`);
      root.style.setProperty("--bp-py", `${py}px`);
      root.style.setProperty("--bp-cx", `${cx}px`);
      root.style.setProperty("--bp-cy", `${cy}px`);
      root.setAttribute("data-bp-active", "");
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(paint);
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      pointer = { x: e.clientX, y: e.clientY };
      schedule();
    };
    const leave = () => {
      pointer = null;
      schedule();
    };
    main.addEventListener("pointermove", move);
    main.addEventListener("pointerleave", leave);
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    schedule();
    return () => {
      cancelAnimationFrame(frame);
      main.removeEventListener("pointermove", move);
      main.removeEventListener("pointerleave", leave);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, []);
  return <div ref={ref} aria-hidden className="blueprint-cursor" />;
}
