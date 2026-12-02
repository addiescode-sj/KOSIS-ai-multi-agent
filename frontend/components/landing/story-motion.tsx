"use client";

import { LazyMotion, useMotionValue, useMotionValueEvent, useReducedMotion, useScroll, useTransform, type MotionValue } from "motion/react";
import * as m from "motion/react-m";
import { useState, type RefObject } from "react";

import { loadedMotionFeatures } from "@/components/motion/features";

import { SceneMarks } from "./scene-marks";
import { SCENES, type Scene } from "./story-scenes";
import { StoryLayout, type StoryText } from "./story-layout";
import { StoryStatic } from "./story-static";

const clamp = (v: number) => Math.min(1, Math.max(0, v));

// The scroll-linked story (T3-75): scrolling through the tall section moves through three plates; within each, the
// question types itself and the drawing strokes in (motion's pathLength), the meter fills. Only the plate index is
// React state (it changes twice); everything else is a motion value written straight to the DOM. Reduced motion:
// each plate shows whole as soon as it is reached. Loaded after hydration (./lazy-story).
export function StoryMotion({ t, target }: { t: StoryText; target: RefObject<HTMLElement | null> }) {
  const { scrollYProgress } = useScroll({ target, offset: ["start start", "end end"] });
  const at = useTransform(scrollYProgress, (p) => Math.min(0.99999, Math.max(0, p)) * SCENES.length);
  const [index, setIndex] = useState(0);
  useMotionValueEvent(at, "change", (v) => setIndex(Math.min(SCENES.length - 1, Math.floor(v))));
  const reduce = useReducedMotion() ?? false;
  const features = loadedMotionFeatures(); // loaded with this chunk; null only if that failed
  if (!features) return <StoryStatic t={t} />;
  const s = SCENES[index];
  return (
    <LazyMotion features={features} strict>
      <StoryLayout
        t={t}
        counter={s.counter}
        // key: a new plate starts with fresh transforms (each closes over its own index)
        question={<Typed key={index} text={s.question} at={at} index={index} still={reduce} />}
        label={s.question}
        note={s.note}
        plate={`PLATE 0${index + 1} / 0${SCENES.length}`}
        meter={SCENES.map((x, i) => <Meter key={x.counter} at={at} index={i} />)}
        drawing={<Plate key={index} scene={s} at={at} index={index} still={reduce} />}
        hint={<ScrollHint text={t.storyHint} at={at} />}
      />
    </LazyMotion>
  );
}

// "스크롤해 보세요" in the middle of the stage: fully there at the start, gone a little way into the first plate
function ScrollHint({ text, at }: { text: string; at: MotionValue<number> }) {
  const opacity = useTransform(at, [0, 0.12], [1, 0]);
  return (
    <m.p style={{ opacity }} className="glass flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-medium text-accent-fg">
      {text}
      <span aria-hidden className="animate-bounce motion-reduce:animate-none">↓</span>
    </m.p>
  );
}

function useLocal(at: MotionValue<number>, index: number, still: boolean, map: (local: number) => number) {
  const done = useMotionValue(1);
  const local = useTransform(at, (v) => map(clamp(v - index)));
  return still ? done : local;
}

// The whole question is always laid out; the part not typed yet is there but transparent. Line breaks are then set
// once by the full sentence (word-break: keep-all would otherwise move a growing word to the next line mid-typing).
function Typed({ text, at, index, still }: { text: string; at: MotionValue<number>; index: number; still: boolean }) {
  const chars = [...text];
  const shown = useLocal(at, index, still, (l) => clamp(l * 1.7));
  const count = (p: number) => Math.ceil(chars.length * p);
  const typed = useTransform(shown, (p) => chars.slice(0, count(p)).join(""));
  const rest = useTransform(shown, (p) => chars.slice(count(p)).join(""));
  return (
    <span aria-hidden>
      <span className="landing-typed">
        <m.span>{typed}</m.span>
        <span className="landing-caret" />
      </span>
      <m.span className="text-transparent">{rest}</m.span>
    </span>
  );
}

function Meter({ at, index }: { at: MotionValue<number>; index: number }) {
  const fill = useTransform(at, (v) => clamp(v - index));
  return (
    <span className="landing-meter">
      <m.span className="landing-meter-fill" style={{ scaleX: fill }} />
    </span>
  );
}

function Plate({ scene, at, index, still }: { scene: Scene; at: MotionValue<number>; index: number; still: boolean }) {
  const draw = useLocal(at, index, still, (l) => clamp((l - 0.03) / 0.8));
  const letters = useLocal(at, index, still, (l) => clamp(l * 2.2));
  return (
    <g>
      <m.g style={{ opacity: letters }}>
        <SceneMarks scene={scene} />
      </m.g>
      {scene.strokes.map((p, i) => <Stroke key={i} d={p.d} kind={p.kind} draw={draw} stagger={(i % 5) * 0.075} />)}
    </g>
  );
}

function Stroke({ d, kind, draw, stagger }: { d: string; kind?: string; draw: MotionValue<number>; stagger: number }) {
  const length = useTransform(draw, (p) => clamp((p - stagger) / (1 - stagger)));
  return <m.path d={d} data-kind={kind} style={{ pathLength: length }} />;
}
