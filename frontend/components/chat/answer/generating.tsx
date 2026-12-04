import { AlertTriangle, Loader2, RotateCw } from "@/components/icons";

import { Card } from "@/components/ui/card";
import {
  GeneratingStatus, nowStep, numberSlot, progress, readings, turnState, type GeneratingUserMessage,
} from "@/lib/chat/answer";
import type { ChatMessage } from "@/types/chat";

import { AnswerSkeleton } from "./answer-skeleton";
import { ReadingLines } from "./reading-lines";
import { Steps } from "./steps";
import { COPY } from "@/lib/copy";

const HEAD: Record<GeneratingStatus, GeneratingUserMessage> = {
  [GeneratingStatus.WORKING]: COPY.generating.working,
  [GeneratingStatus.RECONNECTING]: COPY.generating.reconnecting,
  [GeneratingStatus.STOPPED]: COPY.generating.stopped,
  [GeneratingStatus.INCOMPLETE]: COPY.generating.incomplete,
};

// The card is over (stopped or cut off): no spinner, a warning mark instead
const ENDED: ReadonlySet<GeneratingStatus> = new Set([GeneratingStatus.STOPPED, GeneratingStatus.INCOMPLETE]);

// The generating screen (T3-105): the four steps, one line on what is being done now, the table phase 1 reads with the
// conditions read in the question, and the answer's skeleton where the result card will land. Node names and their times stay in the trace, not on the screen. A reconnect
// (api.md 2 error) replaces the steps with its own state; a draft left by a turn that never finished is kept, marked
// unfinished.
export function Generating({ message, draft, running }: { message: ChatMessage; draft: string; running: boolean }) {
  const state = turnState(message, running);
  const working = state === GeneratingStatus.WORKING;
  const head = HEAD[state];
  return (
    <Card className="space-y-5 p-6" data-state={state}>
      <div className="flex items-center gap-3">
        {working && <Loader2 size={20} className="animate-spin text-brand-fg" />}
        {state === GeneratingStatus.RECONNECTING && <RotateCw size={20} className="animate-spin text-warning" />}
        {ENDED.has(state) && <AlertTriangle size={20} className="text-mute" />}
        {/* the one live region: while working, its second line follows the step (read only when it changes) */}
        <div role="status">
          <h2 className="font-semibold">{head.title}</h2>
          <p className="text-[13px] text-sub">{working ? COPY.generating.now[nowStep(message)] : head.text}</p>
        </div>
      </div>
      {state === GeneratingStatus.RECONNECTING ? (
        <p className="rounded-xl bg-warning-wash px-4 py-2.5 text-[13px] text-warning">{COPY.generating.reconnectNote}</p>
      ) : (
        <Steps done={progress(message)} />
      )}
      {working && <ReadingLines entries={readings(message)} />}
      {working && <AnswerSkeleton number={numberSlot(message)} />}
      {state === GeneratingStatus.INCOMPLETE && (
        <p role="alert" className="flex items-center gap-2 rounded-xl bg-warning-wash px-4 py-2.5 text-[13px] text-warning">
          <AlertTriangle size={15} />
          {COPY.generating.incompleteWarning}
        </p>
      )}
      {draft && <p aria-busy={running} className="text-[15px] leading-relaxed whitespace-pre-wrap text-sub">{draft}</p>}
    </Card>
  );
}
