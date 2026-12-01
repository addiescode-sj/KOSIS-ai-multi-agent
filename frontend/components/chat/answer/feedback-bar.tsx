"use client";

import { ThumbsDown, ThumbsUp, X } from "@/components/icons";
import { useRef, useState } from "react";
import { cn } from "cn";

import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import type { TurnFeedback } from "@/lib/chat/schemas";
import {
  CATEGORY_LABELS, FEEDBACK_CATEGORIES, type FeedbackCategory, type FeedbackInput, feedbackProblem, type FeedbackValue,
  REASON_MAX,
} from "@/lib/feedback/feedback";
import { useSendFeedback } from "@/lib/feedback/use-feedback";
import { COPY } from "@/lib/copy";

// 👍/👎 under one answer (api.md 3장). A thumb sends the value at once (category null), so closing the panel without
// a choice still keeps it; a choice (+ reason, required for 기타) sent from the panel replaces it. What the screen
// shows is the request in flight, else the last one the server took: a failed send falls back by itself.
export function FeedbackBar({ requestId, initial, onSaved }: {
  requestId: string;
  initial: TurnFeedback | null;
  onSaved?: (feedback: TurnFeedback) => void;
}) {
  const mutation = useSendFeedback();
  const [saved, setSaved] = useState<TurnFeedback | null>(initial);
  const [open, setOpen] = useState(false);
  const [category, setCategory] = useState<FeedbackCategory | null>(null);
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const thumbs = useRef<HTMLDivElement>(null); // closing the panel puts the focus back on the pressed thumb (T3-78)

  const shown = mutation.isPending && mutation.variables ? mutation.variables.value : saved?.value ?? null;
  const failed = mutation.data && !mutation.data.ok ? mutation.data.message : null;

  function send(input: FeedbackInput, close: boolean) {
    mutation.mutate(input, {
      onSuccess: (result) => {
        if (!result.ok) return;
        const feedback = { value: input.value, category: input.category };
        setSaved(feedback);
        onSaved?.(feedback);
        if (close) closePanel();
      },
    });
  }

  function closePanel() {
    setOpen(false);
    // the pressed thumb, else the first (a failed send leaves none pressed)
    (thumbs.current?.querySelector<HTMLButtonElement>("[aria-pressed=true]") ?? thumbs.current?.querySelector("button"))?.focus();
  }

  function pick(value: FeedbackValue) {
    mutation.reset();
    setProblem(null);
    setOpen(true);
    if (value === shown) return; // the same thumb again only reopens the choices
    setCategory(null);
    send({ requestId, value, category: null }, false);
  }

  function submit() {
    if (!shown) return;
    const input = { requestId, value: shown, category, reason };
    const bad = feedbackProblem(input);
    if (bad) return setProblem(bad);
    send(input, true);
  }

  const choices = shown ? FEEDBACK_CATEGORIES[shown] : [];
  return (
    <div className="space-y-3 border-t border-line pt-4" data-testid="feedback">
      <div ref={thumbs} className="flex flex-wrap items-center gap-2">
        <span className="text-[13px] text-sub">{COPY.feedback.ask}</span>
        <Thumb value="up" active={shown === "up"} onClick={() => pick("up")} />
        <Thumb value="down" active={shown === "down"} onClick={() => pick("down")} />
        {saved?.category && !open && (
          <span className="text-xs text-mute">{COPY.feedback.sent(CATEGORY_LABELS[saved.category as FeedbackCategory] ?? saved.category)}</span>
        )}
      </div>
      {open && shown && (
        <div className="glass-inset space-y-3 rounded-xl p-4" role="group" aria-label={COPY.feedback.groupLabel}>
          <div className="flex items-center justify-between">
            <p className="text-[13px] font-medium">{shown === "up" ? COPY.feedback.whatGood : COPY.feedback.whatBad} <span className="font-normal text-mute">{COPY.feedback.optional}</span></p>
            <button type="button" aria-label={COPY.feedback.close} onClick={() => { mutation.reset(); closePanel(); }}
              className="cursor-pointer rounded-md p-1 text-mute hover:bg-surface-2 hover:text-ink">
              <X size={15} />
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {choices.map((c) => (
              <Chip key={c} active={category === c} aria-pressed={category === c}
                onClick={() => { mutation.reset(); setProblem(null); setCategory(category === c ? null : c); }}>
                {CATEGORY_LABELS[c]}
              </Chip>
            ))}
          </div>
          <div>
            <textarea
              rows={2}
              value={reason}
              maxLength={REASON_MAX}
              onChange={(e) => { mutation.reset(); setProblem(null); setReason(e.target.value); }}
              placeholder={category === "other" ? COPY.feedback.reasonRequired : COPY.feedback.reasonOptional}
              aria-label={COPY.feedback.reasonLabel}
              className="w-full resize-none rounded-lg border border-line bg-surface px-3 py-2 text-[13px] outline-none focus:border-brand-500"
            />
            <p className="text-right text-xs text-mute tabular-nums">{[...reason].length}/{REASON_MAX}</p>
          </div>
          <div className="flex items-center justify-end gap-2">
            <Button size="sm" onClick={submit} disabled={mutation.isPending || (category === null && !reason.trim())}>{COPY.feedback.submit}</Button>
          </div>
        </div>
      )}
      {(problem ?? failed) && <p role="alert" className="text-[13px] text-danger">{problem ?? failed}</p>}
      {mutation.data?.ok && !open && <p className="sr-only" role="status">{COPY.feedback.sentStatus}</p>}
    </div>
  );
}

function Thumb({ value, active, onClick }: { value: FeedbackValue; active: boolean; onClick: () => void }) {
  const Icon = value === "up" ? ThumbsUp : ThumbsDown;
  const label = value === "up" ? COPY.feedback.up : COPY.feedback.down;
  return (
    <button type="button" onClick={onClick} aria-label={label} aria-pressed={active} title={label}
      className={cn(
        "flex size-8 cursor-pointer items-center justify-center rounded-lg border transition-colors",
        active ? "border-brand-600 bg-brand-50 text-brand-fg" : "border-line bg-surface text-sub hover:border-brand-300 hover:text-brand-fg",
      )}>
      <Icon size={15} />
    </button>
  );
}
