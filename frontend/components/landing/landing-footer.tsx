import { COPY } from "@/lib/copy";

// How an answer is made, in three steps (T3-75).
export function LandingFooter() {
  const t = COPY.landing;
  return (
    <footer className="relative z-10 border-t border-line bg-surface">
      <div className="mx-auto grid max-w-[1600px] grid-cols-3 gap-x-0 gap-y-5 px-6 py-7 md:flex md:items-center md:px-[4vw]">
        <p className="col-span-3 text-sm font-bold md:w-[32%]">
          <span className="mb-1 block font-mono text-[11px] font-normal tracking-[0.15em] text-brand-fg">{t.footIntro[0]}</span>
          {t.footIntro[1]}
        </p>
        {t.steps.map((s, i) => (
          <p key={s.tag} className={`text-[13px] leading-relaxed text-sub md:flex-1 md:border-l md:border-line md:px-5 ${i ? "border-l border-line px-2" : "pr-2"}`}>
            <span className="mb-0.5 block font-mono text-[11px] tracking-wider text-brand-fg">{s.tag}</span>
            {s.text}
          </p>
        ))}
      </div>
    </footer>
  );
}
