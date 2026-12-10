import {
  Ban, CalendarX2, CircleSlash, ListX, Scale, SearchX, Sigma, WifiOff, type KosisIcon,
} from "@/components/icons";

import { RevealText } from "@/components/motion/reveal-text";
import { Chip } from "@/components/ui/chip";
import { refusalReason, refusalTitle } from "@/lib/chat/answer";
import { EXAMPLES } from "@/lib/chat/examples";
import type { ChatResult } from "@/lib/chat/schemas";
import type { Ask } from "@/types/chat";

import { Notice } from "./notice";
import { COPY } from "@/lib/copy";

const REASON_ICONS: Record<string, KosisIcon> = {
  no_period: CalendarX2, no_item: SearchX, class_mismatch: ListX, unit_mismatch: Scale,
  not_aggregatable: Sigma, causal: Ban, missing_value: CircleSlash, out_of_scope: SearchX, server_off: WifiOff,
};

export function Refused({ result, live = false, onAsk }: { result: ChatResult; live?: boolean; onAsk?: Ask }) {
  const reason = refusalReason(result);
  const { title, tone } = refusalTitle(reason, result.stat_answer?.refusal?.message);
  const available = result.stat_answer?.refusal?.available;
  const suggest = reason === "causal" || reason === "out_of_scope" || result.route === "refuse";
  return (
    <>
      <Notice icon={(reason && REASON_ICONS[reason]) || SearchX} tone={tone} title={title}>
        <p className="whitespace-pre-wrap"><RevealText text={result.answer} live={live} /></p>
        {available && <p>{COPY.refused.available} <b className="text-ink">{available}</b></p>}
        {reason !== "server_off" && <p>{COPY.refused.retry}</p>}
      </Notice>
      {suggest && onAsk && (
        <div className="glass-inset rounded-xl p-4">
          <p className="text-[13px] font-medium">{COPY.refused.suggest}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            {(reason === "server_off" ? EXAMPLES : EXAMPLES.slice(1, 3) /* demo: the first scenario asks back instead of answering */).map((e) => <Chip key={e} onClick={() => onAsk(e)}>{e}</Chip>)}
          </div>
        </div>
      )}
    </>
  );
}
