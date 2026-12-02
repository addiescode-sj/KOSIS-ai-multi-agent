// Words of an answer sentence for the live reveal (T3-91). The text is cut only at whitespace (the backend's
// token boundary), so a number like "3,164명," is never split; joined back, the pieces are the text itself.

// The whole reveal ends within this, however long the answer is
export const REVEAL_MS = 1200;
const STEP_MAX_MS = 40;

export type RevealPiece = { text: string; delayMs: number | null }; // null: whitespace, shown as it is

export function revealPieces(text: string): RevealPiece[] {
  const parts = text.split(/(\s+)/).filter((p) => p !== "");
  const words = parts.filter((p) => !/^\s+$/.test(p)).length;
  const step = words > 0 ? Math.min(STEP_MAX_MS, REVEAL_MS / words) : 0;
  let i = 0;
  return parts.map((p) => (/^\s+$/.test(p) ? { text: p, delayMs: null } : { text: p, delayMs: Math.round(step * i++) }));
}
