import { SceneMarks } from "./scene-marks";
import { SCENES } from "./story-scenes";
import { StoryLayout, type StoryText } from "./story-layout";

// The story before its scroll code arrives, without JS, or if that code fails to load (T3-75): the first plate,
// fully drawn, with its whole question. Same frame as the scroll-linked version.
export function StoryStatic({ t }: { t: StoryText }) {
  const s = SCENES[0];
  return (
    <StoryLayout
      t={t}
      counter={s.counter}
      question={
        <span aria-hidden className="landing-typed">
          {s.question}
          <span className="landing-caret" />
        </span>
      }
      label={s.question}
      note={s.note}
      plate={`PLATE 01 / 0${SCENES.length}`}
      meter={SCENES.map((x) => <span key={x.counter} className="landing-meter" />)}
      drawing={
        <g>
          <SceneMarks scene={s} />
          {s.strokes.map((p, i) => <path key={i} d={p.d} data-kind={p.kind} />)}
        </g>
      }
    />
  );
}
