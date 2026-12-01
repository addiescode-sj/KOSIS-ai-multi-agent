"use client";

import { useChat } from "@ai-sdk/react";
import { DefaultChatTransport } from "ai";
import { ArrowUp, Calculator, FileCheck2, MessageSquareText, Sparkles } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { AppShell } from "@/components/app-shell";
import { LazyScrollReveal } from "@/components/motion/lazy";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth/use-me";
import { useOnline } from "@/lib/browser/use-online";
import { requestIdOf, threadIdOf } from "@/lib/chat/answer";
import { conversations, feedbackOf, setTurnFeedback, titleOf } from "@/lib/chat/conversations";
import { ANSWER_ERRORS, type ErrorView, errorView } from "@/lib/chat/errors";
import { EXAMPLES } from "@/lib/chat/examples";
import { QUESTION_MAX, type TurnFeedback } from "@/lib/chat/schemas";
import { sessionHeaders } from "@/lib/chat/session";
import { streamAbort } from "@/lib/chat/screen-events";
import { textOf } from "@/lib/chat/text";
import { useTrack } from "@/lib/events/use-track";
import { useLit } from "@/lib/ui/use-lit";
import { ChatListChange, chatListChanged } from "@/lib/chat/queries";
import type { ChatMessage, InputMethod } from "@/types/chat";
import type { Conversation } from "@/types/conversation";

import { AssistantMessage } from "./answer/assistant-message";
import { Composer } from "./composer";
import { ErrorCard } from "./error-card";
import { FeatureCard } from "./feature-card";
import { ConversationHistory } from "./history/conversation-history";
import { useAnswerScroll } from "./use-answer-scroll";
import { COPY } from "@/lib/copy";

// One conversation. `/main` starts a new one (empty state = the prototype home); the first question moves the URL to
// /chat/<id> without a remount. The backend thread_id from `meta` goes back with the next question so follow-ups
// carry the context (multi-turn). A guest's turns are saved to this browser (lib/conversations) when a reply ends;
// a member's are saved by the backend (the thread id is the conversation id, so the URL moves to it).
// T3-55: a 되묻기 option is sent with input_method clarify_option, 다시 시도 with retry_of (the failed request_id);
// stopping or leaving while an answer streams logs stream_abort (elapsed_ms since the question was sent).
export function Chat({ id, initial, prefill }: { id: string; initial: Conversation | null; prefill?: string }) {
  const auth = useAuth();
  const member = auth.status === "member";
  const keeps = auth.status === "member" && auth.me.save_history;
  const keepsRef = useRef(false);
  useEffect(() => { keepsRef.current = keeps || (member && initial !== null); }, [keeps, member, initial]);
  const client = useQueryClient();
  const threadId = useRef<string | null>(initial?.threadId ?? null);
  const [activeId, setActiveId] = useState(initial?.id ?? id);
  // turns this screen opened with (a restored conversation): shown as they are, without the T3-64 entrance
  const [openedWith] = useState(() => new Set(initial?.messages.map((m) => m.id) ?? []));
  const [transport] = useState(() => new DefaultChatTransport<ChatMessage>({ api: "/api/chat" }));
  // the login cookie goes with every request; a guest also names its session (X-Session-Id, contract 1장)
  const headers = () => (member ? {} : sessionHeaders());
  const { messages, sendMessage, status, stop, error, regenerate } = useChat<ChatMessage>({
    id,
    messages: initial?.messages ?? [],
    transport,
    // One render per 50 ms instead of per token: the draft is the whole text so far, so a skipped update loses
    // nothing, and the smooth scroll below no longer restarts on every token.
    throttle: 50,
    onData: (part) => {
      if (part.type !== "data-meta") return;
      threadId.current = part.data.threadId;
      if (keepsRef.current) {
        window.history.replaceState(null, "", `/chat/${part.data.threadId}`);
        setActiveId(part.data.threadId);
      }
    },
  });
  const busy = status === "submitted" || status === "streaming";
  const online = useOnline();
  // the conversation's light rises one frame after its screen is up, so the CSS transition runs (T3-71)
  const hasTurns = messages.length > 0;
  const [lit, setLit] = useState(false);
  useEffect(() => {
    if (!hasTurns) return;
    const frame = requestAnimationFrame(() => setLit(true));
    return () => cancelAnimationFrame(frame);
  }, [hasTurns]);
  const bottom = useRef<HTMLDivElement>(null);
  const track = useTrack();
  const startedAt = useRef<number | null>(null); // when the streaming question was sent; null when none runs
  const turns = messages.filter((m) => m.role === "user").length;
  const lastAnswer = messages.at(-1)?.role === "assistant" ? messages.at(-1)! : null;
  const abortRef = useRef<() => void>(() => {});
  useEffect(() => {
    abortRef.current = () => {
      const fields = streamAbort(
        { requestId: lastAnswer ? requestIdOf(lastAnswer) : null, threadId: threadId.current, turn: turns },
        startedAt.current, Date.now(),
      );
      startedAt.current = null; // one event per stream
      if (fields) track("stream_abort", fields);
    };
  });
  useEffect(() => {
    if (!busy) startedAt.current = null; // the answer ended on its own
  }, [busy]);
  useEffect(() => {
    // leaving the page (reload, close, another site) or this screen (another conversation) while an answer streams
    const leave = () => abortRef.current();
    window.addEventListener("beforeunload", leave);
    return () => {
      window.removeEventListener("beforeunload", leave);
      leave();
    };
  }, []);

  useAnswerScroll(messages, status, openedWith, bottom);

  useEffect(() => {
    if (busy || messages.length === 0) return; // save when a reply ends (done, stopped or failed)
    if (member) {
      void chatListChanged(client, ChatListChange.TURN_SAVED);
      return;
    }
    conversations.save({ id, title: titleOf(messages), threadId: threadId.current, updatedAt: Date.now(), messages });
  }, [busy, id, messages, member, client]);

  function send(text: string, inputMethod: InputMethod = "direct") {
    if (!text.trim() || busy || !online) return; // offline: the notice on top says why (T3-73)
    if (messages.length === 0 && window.location.pathname !== `/chat/${id}`) {
      window.history.replaceState(null, "", `/chat/${id}`); // Next's router picks this up; no remount
    }
    startedAt.current = Date.now();
    sendMessage({ text: text.trim() }, { body: { threadId: threadId.current, inputMethod }, headers: headers() });
  }

  function retry() {
    const failure = lastAnswer?.parts.findLast((p) => p.type === "data-failure");
    const retryOf = (failure?.type === "data-failure" ? failure.data.requestId : null) ?? (lastAnswer ? requestIdOf(lastAnswer) : null);
    startedAt.current = Date.now();
    void regenerate({ body: { threadId: threadId.current, retryOf }, headers: headers() });
  }

  function stopAnswer() {
    abortRef.current();
    void stop();
  }

  function keepFeedback(requestId: string, feedback: TurnFeedback) {
    if (!member) setTurnFeedback(id, requestId, feedback); // a member's comes back with GET /chat/{id}
  }

  const failure = lastAnswer?.parts.findLast((p) => p.type === "data-failure");
  const failed = failure?.type === "data-failure" ? failure.data : null;
  const canRetry = failed?.status !== 422; // bad input: the same again fails
  // T3-73: the card's sentence comes from the error code. No data-failure part means the browser's own request to
  // /api/chat failed: offline, or the service could not be reached.
  const errorCard: ErrorView = failed
    ? failed.status === 422 ? { title: "질문을 다시 확인해 주세요", text: error?.message ?? "" } : errorView(failed.code, error?.message)
    : online ? ANSWER_ERRORS.network_error : ANSWER_ERRORS.offline;

  if (messages.length === 0) return <Home prefill={prefill} onSend={send} note={!member ? COPY.home.note.guest : keeps ? COPY.home.note.saved : COPY.home.note.off} />;

  return (
    <AppShell title={titleOf(messages)} sub={!member ? COPY.chat.sub.guest : keeps || initial ? COPY.chat.sub.saved : COPY.chat.sub.off}>
      <div className="flex gap-6">
      <ConversationHistory activeId={activeId} />
      <div className="lit-surface mx-auto flex min-w-0 max-w-3xl flex-1 flex-col gap-5" data-active={lit || undefined}>
        {messages.map((m, i) =>
          m.role === "user" ? (
            <div key={m.id} className="flex justify-end">
              <p className="max-w-[80%] rounded-2xl rounded-br-md bg-linear-to-b from-brand-600 to-brand-700 px-4 py-2.5 text-[15px] whitespace-pre-wrap text-white shadow-[0_8px_24px_rgba(34,87,232,0.3)]">
                {textOf(m)}
              </p>
            </div>
          ) : (
            <AssistantMessage key={m.id} message={m} running={busy && i === messages.length - 1} live={!openedWith.has(m.id)} onAsk={send}
              threadId={threadIdOf(m) ?? initial?.threadId ?? null} turn={messages.slice(0, i).filter((x) => x.role === "user").length}
              feedback={feedbackOf(initial, requestIdOf(m))} onFeedback={keepFeedback} />
          ),
        )}
        {status === "submitted" && messages.at(-1)?.role === "user" && (
          <AssistantMessage message={{ id: "pending", role: "assistant", parts: [] }} running live onAsk={send} />
        )}
        {error && <ErrorCard view={errorCard} requestId={failed?.requestId ?? null} onRetry={canRetry && online ? retry : undefined} />}
        <div ref={bottom} />
        <Composer busy={busy} disabled={!online} onSend={send} onStop={stopAnswer} placeholder={COPY.composer.followUp} />
      </div>
      </div>
    </AppShell>
  );
}

const FEATURES = [Calculator, FileCheck2, MessageSquareText].map((icon, i) => ({ icon, ...COPY.home.features[i] }));

function Home({ prefill, onSend, note }: { prefill?: string; onSend: (text: string) => void; note: string }) {
  const [text, setText] = useState(prefill ?? "");
  const lit = useLit();
  return (
    <AppShell>
      <div className="lit-surface mx-auto flex max-w-3xl flex-col items-center pt-6 text-center md:pt-10" data-active>
        <span className="inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-3 py-1 text-xs font-semibold text-accent-fg">
          <Sparkles size={13} />{COPY.home.badge}
        </span>
        <h2 className="mt-5 text-[28px] whitespace-normal leading-tight font-bold tracking-tight md:text-[34px]">
          {COPY.home.headline[0]}<span className="text-brand-fg">{COPY.home.headline[1]}</span>{COPY.home.headline[2]}
        </h2>
        <p className="mt-4 text-[15px] text-sub">{COPY.home.lead}</p>

        {/* .lit: the edge lights on focus and runs faster while typing (T3-71) */}
        <form onPointerMove={lit.onPointerMove} onSubmit={(e) => { e.preventDefault(); onSend(text); }}
          className="lit group mt-10 w-full rounded-3xl p-3 text-left shadow-elev-2">
            <textarea
              rows={3}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                lit.typing(e);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  onSend(text);
                }
              }}
              placeholder={COPY.home.placeholder}
              aria-label={COPY.composer.label}
              maxLength={QUESTION_MAX}
              className="w-full resize-none bg-transparent px-3 pt-2 text-[15px] outline-none placeholder:text-mute"
            />
            <div className="flex items-center justify-between border-t border-line px-2 pt-3">
              <span className="text-xs text-mute">{note}</span>
              <Button type="submit" disabled={!text.trim()} className="duration-500 group-data-typing:shadow-glow-lg"><ArrowUp />{COPY.home.submit}</Button>
            </div>
        </form>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {EXAMPLES.map((e) => (
            <button key={e} type="button" onClick={() => onSend(e)}
              className="cursor-pointer rounded-full border border-line bg-surface/60 px-3.5 py-1.5 text-[13px] text-sub backdrop-blur transition-[color,border-color,box-shadow] hover:border-brand-fg hover:text-ink hover:shadow-glow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-fg">
              {e}
            </button>
          ))}
        </div>

        <div className="mt-14 grid w-full gap-4 text-left md:grid-cols-3">
          {FEATURES.map((f) => (
            <LazyScrollReveal key={f.t}>
              <FeatureCard>
                <span className="flex size-10 items-center justify-center rounded-xl bg-linear-to-b from-brand-500 to-brand-600 text-white shadow-[0_4px_12px_rgba(34,87,232,0.28)] transition-shadow duration-500 group-hover:shadow-glow-md"><f.icon size={18} /></span>
                <h3 className="mt-4 text-[15px] font-semibold">{f.t}</h3>
                <p className="mt-1.5 text-[13px] leading-relaxed text-sub">{f.d}</p>
              </FeatureCard>
            </LazyScrollReveal>
          ))}
        </div>
      </div>
    </AppShell>
  );
}
