"use client";

import { useEffect, useRef } from "react";

const STEP = 40; // fine grid line spacing of .blueprint-ground (globals.css)
const IDLE_MS = 120; // no pointer move for this long counts as "stopped"
const CONTROLS = "a, button, input, textarea, select, label, [role=button], [role=tab], form.lit";

// Pointer "measuring" on the blueprint ground (T3-75): while the pointer moves ([data-bp-live]) the grid around it
// darkens and the grid lines and ruler ticks at the nearest grid point light up, following it every frame. When it
// stops, the darker patch widens and fades and the lines fade (CSS transitions in globals.css), so nothing stays on.
// Writes CSS variables on the [data-blueprint] shell root in a rAF, no React state (DESIGN 7.2). It also keeps the
// sidebar ruler's origin on the grid's top edge while the page scrolls.
export function BlueprintCursor() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const main = ref.current?.parentElement;
    const root = main?.closest<HTMLElement>("[data-blueprint]");
    if (!main || !root) return;
    let frame = 0;
    let idle: ReturnType<typeof setTimeout> | undefined;
    let pointer: { x: number; y: number } | null = null;

    const stop = () => root.removeAttribute("data-bp-live");
    const paint = () => {
      frame = 0;
      const box = main.getBoundingClientRect();
      root.style.setProperty("--bp-oy", `${box.top}px`);
      if (!pointer) return;
      const px = pointer.x - box.left;
      const py = pointer.y - box.top;
      root.style.setProperty("--bp-px", `${px}px`);
      root.style.setProperty("--bp-py", `${py}px`);
      // from the first inner line: line 0 is the edge, where the two rulers meet in the corner
      root.style.setProperty("--bp-cx", `${Math.max(STEP, Math.round(px / STEP) * STEP)}px`);
      root.style.setProperty("--bp-cy", `${Math.max(STEP, Math.round(py / STEP) * STEP)}px`);
    };
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(paint);
    };
    const move = (e: PointerEvent) => {
      if (e.pointerType !== "mouse") return;
      // over a control the control shows its own hover; the measuring marks would compete with it
      if (e.target instanceof Element && e.target.closest(CONTROLS)) {
        clearTimeout(idle);
        stop();
        root.setAttribute("data-bp-off", ""); // cut at once, no fade: the control's dotted outline takes over
        return;
      }
      root.removeAttribute("data-bp-off");
      pointer = { x: e.clientX, y: e.clientY };
      schedule();
      root.setAttribute("data-bp-live", "");
      clearTimeout(idle);
      idle = setTimeout(stop, IDLE_MS);
    };
    const leave = () => {
      pointer = null;
      clearTimeout(idle);
      stop();
    };
    main.addEventListener("pointermove", move);
    main.addEventListener("pointerleave", leave);
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    schedule();
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(idle);
      main.removeEventListener("pointermove", move);
      main.removeEventListener("pointerleave", leave);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, []);
  return <div ref={ref} aria-hidden className="blueprint-cursor" />;
}
