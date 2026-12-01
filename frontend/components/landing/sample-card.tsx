"use client";

import { useState, type ReactNode } from "react";

import { SAMPLES } from "./samples";

// The verified data point on the hero (T3-75): two KOSIS values to switch between, shown as they are (./samples.ts).
// The words and the source line (children) come rendered from the server, so this island imports nothing the app's
// other pages share: adding it does not regroup their chunks (measured, plans/T3-75.md Result).
export function SampleCard({ label, verified, children }: { label: string; verified: string; children: ReactNode }) {
  const [index, setIndex] = useState(0);
  const s = SAMPLES[index];
  return (
    <div className="landing-glow absolute inset-x-6 bottom-8 z-10 md:inset-x-auto md:right-[5%] md:bottom-[7%] md:w-[min(365px,32%)]">
      <div role="group" aria-label={label} className="mb-5 flex gap-5">
        {SAMPLES.map((x, i) => (
          <button
            key={x.id}
            type="button"
            aria-pressed={i === index}
            onClick={() => setIndex(i)}
            className={`border-b py-2 font-mono text-xs tracking-wide transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-fg ${
              i === index ? "border-brand-fg text-brand-fg" : "border-brand-200 text-mute hover:border-brand-fg hover:text-ink"
            }`}
          >
            {i === index && <span aria-hidden className="mr-1.5">●</span>}
            {x.tab}
          </button>
        ))}
      </div>
      <div>
        <div aria-live="polite">
          <p className="flex justify-between font-mono text-[11px] tracking-[0.12em] text-brand-fg">
            <span>{verified}</span>
            <span>{`0${index + 1} / 0${SAMPLES.length}`}</span>
          </p>
          <p className="mt-3 text-[17px] font-bold tracking-tight text-ink">{s.title}</p>
          {/* key: the new value fades in when the sample changes */}
          <p key={s.id} className="mt-1 animate-in fade-in duration-500 motion-reduce:animate-none">
            <span className="font-mono text-[52px] leading-none tracking-[-0.06em] text-brand-fg md:text-[clamp(48px,5vw,74px)]">{s.value}</span>
            <span className="ml-1.5 text-[17px] font-semibold text-sub">{s.unit}</span>
          </p>
        </div>
        {children}
      </div>
    </div>
  );
}
