import { HelpCircle } from "@/components/icons";

import { Chip } from "@/components/ui/chip";
import type { ChatResult } from "@/lib/chat/schemas";
import type { Ask } from "@/types/chat";

import { Notice } from "./notice";
import { COPY } from "@/lib/copy";

export function Clarify({ result, onAsk }: { result: ChatResult; onAsk?: Ask }) {
  const options = result.stat_answer?.clarify_options ?? [];
  return (
    <>
      <Notice icon={HelpCircle} tone="brand" title={result.answer}>
        <p>{COPY.clarify.text}</p>
      </Notice>
      {options.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {options.map((o) => <Chip key={o} onClick={onAsk && (() => onAsk(o, "clarify_option"))}>{o}</Chip>)}
        </div>
      )}
      <p className="text-xs text-mute">{COPY.clarify.hint}</p>
    </>
  );
}
