import type { Scene } from "./story-scenes";

// The lettering of a story plate (T3-75): the big outlined word and the small labels.
export function SceneMarks({ scene }: { scene: Scene }) {
  return (
    <>
      <text x={scene.word.x} y={272} className="landing-plate-word">{scene.word.text}</text>
      {scene.marks.map(([text, x, y]) => (
        <text key={text} x={x} y={y} className="landing-plate-mark">{text}</text>
      ))}
    </>
  );
}
