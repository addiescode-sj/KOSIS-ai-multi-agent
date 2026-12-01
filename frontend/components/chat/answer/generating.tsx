import { AlertTriangle, Check, Loader2, RotateCw } from "@/components/icons";

import { Card } from "@/components/ui/card";
import { GeneratingStatus, NODE_LABELS, progress, turnState, type GeneratingUserMessage } from "@/lib/chat/answer";
import type { ChatMessage } from "@/types/chat";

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

// The generating screen: search nodes done so far and the answer draft. A reconnect (api.md 2 error) replaces the
// steps with its own state; a draft left by a turn that never finished is kept, marked unfinished.
export function Generating({ message, draft, running }: { message: ChatMessage; draft: string; running: boolean }) {
  const state = turnState(message, running);
  const done = progress(message);
  const nodes = message.parts.flatMap((p) => (p.type === "data-node" ? [p.data] : []));
  const head = HEAD[state];
  return (
    <Card className="space-y-5 p-6" data-state={state}>
      <div className="flex items-center gap-3">
        {state === GeneratingStatus.WORKING && <Loader2 size={20} className="animate-spin text-brand-fg" />}
        {state === GeneratingStatus.RECONNECTING && <RotateCw size={20} className="animate-spin text-warning" />}
        {ENDED.has(state) && <AlertTriangle size={20} className="text-mute" />}
        <div role="status">
          <h2 className="font-semibold">{head.title}</h2>
          <p className="text-[13px] text-sub">{head.text}</p>
        </div>
      </div>
      {state === GeneratingStatus.RECONNECTING ? (
        <p className="rounded-xl bg-warning-wash px-4 py-2.5 text-[13px] text-warning">{COPY.generating.reconnectNote}</p>
      ) : (
        <Steps done={done} />
      )}
      {nodes.length > 0 && state !== GeneratingStatus.RECONNECTING && (
        <ol className="space-y-1 text-[13px] text-sub">
          {nodes.map((n) => (
            <li key={n.name} className="flex items-center gap-2">
              <Check size={14} className="text-brand-fg" />
              {NODE_LABELS[n.name] ?? n.name}
              <span className="tabular-nums text-mute">{(n.seconds * 1000).toFixed(0)} ms</span>
            </li>
          ))}
        </ol>
      )}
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
