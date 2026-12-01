import type { Metadata } from "next";

import { LandingFooter } from "@/components/landing/landing-footer";
import { LandingHeader } from "@/components/landing/landing-header";
import { LandingHero } from "@/components/landing/landing-hero";
import { LazyStory } from "@/components/landing/lazy-story";
import { SkipLink } from "@/components/skip-link";
import { COPY } from "@/lib/copy";

export const metadata: Metadata = { title: `${COPY.app.name} — 정확한 숫자로 그려내는 대한민국` };

// `/`: the landing page (T3-75). The new-chat screen is `/main`.
export default function Page() {
  const t = COPY.landing;
  return (
    <div className="landing-ground min-h-svh">
      {/* the hero's drawing, fetched with the HTML instead of after the CSS */}
      <link rel="preload" as="image" href="/landing/city-sketch.webp" type="image/webp" />
      <SkipLink />
      <LandingHeader />
      <main id="main" tabIndex={-1} className="outline-none">
        <LandingHero />
        <LazyStory t={{ storyEyebrow: t.storyEyebrow, storyCaption: t.storyCaption, storyScroll: t.storyScroll, storyHint: t.storyHint }} label={t.storyLabel} />
      </main>
      <LandingFooter />
    </div>
  );
}
