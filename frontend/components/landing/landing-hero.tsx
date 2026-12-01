import { ArrowUpRight } from "@/components/icons";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { COPY } from "@/lib/copy";

import { HeroSketch } from "./hero-sketch";
import { SampleCard } from "./sample-card";
import { SampleSource } from "./sample-source";

// The first screen of the landing page (T3-75): the copy on the left, the city blueprint on the right that lights
// up under the pointer, and a verified data point with its source. Server-rendered; only the sketch light and the
// sample switch are client code.
export function LandingHero() {
  const t = COPY.landing;
  return (
    <section id="top" className="relative isolate mx-auto min-h-[calc(100svh-72px)] max-w-[1600px] overflow-hidden">
      <HeroSketch />
      <div className="relative z-10 flex flex-col items-start px-6 pt-14 pb-[460px] md:w-[46%] md:px-[4vw] md:pt-[clamp(56px,8vh,100px)] md:pb-12">
        <p className="flex items-center gap-3 font-mono text-xs tracking-[0.19em] text-brand-fg before:h-px before:w-6 before:bg-brand-fg">
          {t.eyebrow}
        </p>
        <p className="mt-6 border border-brand-200 px-2.5 py-1.5 font-mono text-[11px] tracking-wider text-mute">{t.sheet}</p>
        <h1 className="landing-headline mt-7 font-bold text-ink">
          {t.headline[0]}
          <br />
          <span className="text-brand-fg underline decoration-brand-200 decoration-8 underline-offset-[-2px]">{t.headline[1]}</span>
          <br />
          {t.headline[2]}
          <span aria-hidden className="landing-caret" />
        </h1>
        <p className="mt-7 text-[15px] leading-relaxed text-sub md:text-base">
          {t.lead[0]}
          <br />
          <b className="font-semibold text-ink">{t.lead[1]}</b>
          <br />
          {t.lead[2]}
        </p>
        <Button size="lg" asChild className="mt-9">
          <Link href="/main">
            {t.ask} <ArrowUpRight />
          </Link>
        </Button>
        <p className="mt-12 font-mono text-xs leading-relaxed tracking-wider text-mute">
          {t.trace[0]}
          <br />
          <span className="text-brand-fg">{t.trace[1]}</span>
        </p>
      </div>
      <SampleCard label={t.samples} verified={t.verified}>
        <SampleSource />
      </SampleCard>
    </section>
  );
}
