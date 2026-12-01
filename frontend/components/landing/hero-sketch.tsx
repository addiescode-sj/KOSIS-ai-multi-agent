"use client";

import { useEffect, useRef } from "react";

// The city blueprint behind the hero (T3-75). The drawing is the alpha of /landing/city-sketch.webp used as a CSS
// mask, painted in brand tokens; under the pointer a second, darker copy shows through a circle (the light answers
// the pointer only, DESIGN 1.2). The pointer position goes straight to CSS variables once per frame: no React
// state, so moving the mouse never re-renders. Touch and reduced motion get the still drawing.
export function HeroSketch() {
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = box.current;
    const area = el?.parentElement;
    if (!el || !area || !matchMedia("(pointer: fine)").matches) return;
    let frame = 0;
    let last: PointerEvent | null = null;
    const paint = () => {
      frame = 0;
      if (!last) return;
      const r = el.getBoundingClientRect();
      el.style.setProperty("--px", `${last.clientX - r.left}px`);
      el.style.setProperty("--py", `${last.clientY - r.top}px`);
    };
    const move = (e: PointerEvent) => {
      last = e;
      el.dataset.active = "";
      frame ||= requestAnimationFrame(paint);
    };
    const leave = () => {
      last = null;
      delete el.dataset.active;
    };
    area.addEventListener("pointermove", move);
    area.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(frame);
      area.removeEventListener("pointermove", move);
      area.removeEventListener("pointerleave", leave);
    };
  }, []);

  return (
    <div ref={box} aria-hidden className="landing-sketch">
      <div className="landing-sketch-base" />
      <div className="landing-sketch-hot" />
      <div className="landing-crosshair" />
    </div>
  );
}
