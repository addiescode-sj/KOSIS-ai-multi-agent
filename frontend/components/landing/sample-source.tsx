import { COPY } from "@/lib/copy";

import { SOURCE } from "./samples";

// The source line under the hero's data point (T3-75), as plain text under a rule like the concept: "출처: KOSIS /
// 조사명 / 통계표명" and the 원표 보기 link.
export function SampleSource() {
  return (
    <div className="mt-4 border-t border-brand-200 pt-3 text-[13px] leading-relaxed text-sub">
      <p>
        {COPY.landing.source}: {SOURCE.text}
      </p>
      <a href={SOURCE.url} target="_blank" rel="noreferrer" className="font-medium text-brand-fg underline underline-offset-4 hover:text-ink">
        {COPY.landing.openSource} ↗
      </a>
    </div>
  );
}
