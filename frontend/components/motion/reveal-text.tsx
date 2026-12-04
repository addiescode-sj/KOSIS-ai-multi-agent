import { revealPieces } from "@/lib/motion/reveal";

// An answer sentence that appears word by word on a turn that streamed in on this screen (live, T3-91). Every
// word is in the DOM from the start (only its opacity animates), so copy, drag selection and screen readers get
// the whole sentence at once; a restored turn and reduced motion (globals.css) show it as it is.
// ponytail: starts on mount; if the paragraph is often below the fold, gate animation-play-state on visibility.
export function RevealText({ text, live }: { text: string; live: boolean }) {
  if (!live) return text;
  return revealPieces(text).map((p, i) =>
    p.delayMs === null ? p.text : (
      <span key={i} className="reveal-word" style={{ animationDelay: `${p.delayMs}ms` }}>{p.text}</span>
    ),
  );
}
