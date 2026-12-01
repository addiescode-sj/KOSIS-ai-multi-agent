import type { ReactNode } from "react";

import { Card } from "@/components/ui/card";

import { KakaoLoginButton } from "./kakao-login-button";
import { COPY } from "@/lib/copy";

// Where a login prompt sits: one look per place, the same message and button everywhere else.
export const LoginPromptLayout = {
  INLINE: "inline", // under a list, centered (the /chat list)
  SIDEBAR: "sidebar", // the sidebar footer for a guest
  CARD: "card", // a whole screen that needs a login (settings)
} as const;
export type LoginPromptLayout = (typeof LoginPromptLayout)[keyof typeof LoginPromptLayout];

// The sentences the screens use to ask a guest to log in
export const LOGIN_PROMPT = {
  ANY_DEVICE: COPY.account.prompts.ANY_DEVICE,
  GUEST_TAB: COPY.account.prompts.GUEST_TAB,
  SETTINGS: COPY.account.prompts.SETTINGS,
} as const;

// Any flow that asks a guest to log in: a message and the Kakao login button (GET /auth/kakao/login).
export function LoginPrompt({ layout, message, title, notice, next }: {
  layout: LoginPromptLayout;
  message: string;
  title?: string; // CARD only
  notice?: ReactNode; // CARD only: shown above the title (e.g. why /auth/me failed)
  next?: string | null; // the page to come back to; default: this one
}) {
  if (layout === LoginPromptLayout.INLINE) {
    return (
      <div className="flex flex-col items-center gap-3 pt-2 text-center text-[13px] text-sub">
        {message}
        <KakaoLoginButton size="sm" next={next} />
      </div>
    );
  }
  if (layout === LoginPromptLayout.SIDEBAR) {
    return (
      <div className="rounded-xl bg-canvas p-3.5">
        <p className="text-[13px] leading-relaxed text-sub">{message}</p>
        <KakaoLoginButton className="mt-3" next={next} />
      </div>
    );
  }
  return (
    <Card className="mx-auto max-w-md p-8 text-center">
      {notice && <div className="mb-5 text-left">{notice}</div>}
      {title && <h2 className="text-lg font-semibold">{title}</h2>}
      <p className="mt-1.5 text-sm text-sub">{message}</p>
      <KakaoLoginButton size="lg" className="mt-6" next={next} />
    </Card>
  );
}
