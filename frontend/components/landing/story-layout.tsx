import type { ReactNode } from "react";

// The frame of the landing story (T3-75): a tall section whose screen-high stage sticks while the page scrolls
// through it, copy on the left and the drawing plate on the right. Shared by the server render (./story-static)
// and the scroll-linked version (./story-motion), so swapping one for the other moves nothing. The words come in
// as props from the server page (COPY.landing): the story is client code and keeps out of the app's shared chunks.
export type StoryText = {
  storyEyebrow: string;
  storyCaption: string;
  storyScroll: string;
  storyHint: string;
};

export function StoryLayout({
  t,
  counter,
  question,
  label,
  note,
  plate,
  meter,
  drawing,
  hint,
}: {
  t: StoryText;
  counter: string;
  question: ReactNode;
  label: string;
  note: [string, string];
  plate: string;
  meter: ReactNode;
  drawing: ReactNode;
  hint?: ReactNode; // over the middle of the stage (the scroll version: "스크롤해 보세요" until the reader scrolls)
}) {
  return (
    <div className="sticky top-0 mx-auto flex h-svh min-h-[640px] max-w-[1600px] flex-col overflow-hidden md:grid md:grid-cols-[42%_58%]">
      <div className="flex h-[43%] flex-col px-6 pt-[4vh] pb-3 md:h-auto md:px-[4vw] md:pt-[8vh] md:pb-[7vh]">
        <p className="font-mono text-xs tracking-[0.16em] text-brand-fg">
          {t.storyEyebrow}
        </p>
        <div className="mt-5 h-px bg-brand-200" />
        <p className="mt-6 font-mono text-[13px] text-brand-fg md:mt-[8vh]">
          {counter}
        </p>
        <p className="mt-3 text-[13px] font-semibold text-mute md:mt-5 md:text-[15px]">
          {t.storyCaption}
        </p>
        <h2
          aria-label={label}
          className="landing-question mt-2 font-bold text-ink md:mt-4"
        >
          {question}
        </h2>
        <p className="text-[13px] leading-relaxed text-sub md:max-w-[390px] md:text-[15px]">
          {note[0]}
          <strong className="font-semibold text-brand-fg">{note[1]}</strong>
        </p>
        <div aria-hidden className="mt-auto flex gap-2">
          {meter}
        </div>
        <p className="mt-3 font-mono text-[11px] tracking-wider text-mute">
          {t.storyScroll}
        </p>
      </div>
      <div
        aria-hidden
        className="relative flex-1 px-6 pb-7 md:py-[4vh] md:pr-[4vw] md:pl-0"
      >
        <div className="relative size-full">
          <div className="landing-sketch landing-sketch-faint">
            <div className="landing-sketch-base" />
          </div>
          <div className="landing-ruler top-6" />
          <div className="landing-ruler landing-ruler-bottom bottom-6" />
          <p className="absolute top-[8%] left-[6%] z-10 hidden font-mono sm:block text-[11px] tracking-[0.13em] text-mute">
            NATIONAL STATISTICS
          </p>
          <p className="absolute top-[8%] right-[6%] z-10 font-mono text-[11px] tracking-[0.13em] text-mute">
            {plate}
          </p>
          <svg
            viewBox="0 0 700 700"
            className="landing-plate absolute inset-x-[4%] inset-y-[7%] z-10 h-[86%] w-[92%] overflow-visible"
          >
            {drawing}
          </svg>
          <p className="absolute inset-x-[6%] bottom-[8%] z-10 flex justify-between font-mono text-[11px] tracking-wider text-mute">
            <span>FIG. 02 — QUESTIONS / DATA / SOURCE</span>
          </p>
        </div>
      </div>
      {hint && (
        <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center">
          {hint}
        </div>
      )}
    </div>
  );
}
