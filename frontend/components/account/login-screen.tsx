"use client";

import { CircleAlert } from "@/components/icons";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { loginHref } from "@/lib/auth/login-href";

import { AuthShell } from "./auth-shell";
import { KakaoLoginButton } from "./kakao-login-button";
import { COPY } from "@/lib/copy";

// `/login`. The Kakao callback sends the browser back here with `?error=` when consent was cancelled or Kakao
// failed (contract 6장: "로그인하지 못했습니다", continue as a guest).
export function LoginScreen() {
  const router = useRouter();
  const params = useSearchParams();
  const failed = params.has("error");
  const next = params.get("next");
  return (
    <AuthShell>
      <h1 className="mt-5 text-xl font-semibold">{COPY.login.title}</h1>
      <p className="mt-2 text-sm text-sub">{COPY.login.lead}</p>
      <KakaoLoginButton size="lg" className="mt-7" next={next} />
      <ul className="mt-6 space-y-1.5 rounded-lg bg-warning-wash px-3 py-2.5 text-left text-xs leading-relaxed text-warning">
        <li>{COPY.login.notes[0]}</li>
        <li>{COPY.login.notes[1]}</li>
      </ul>
      <Link href="/main" className="mt-5 inline-block text-sm font-medium text-sub hover:text-ink">{COPY.login.guest}</Link>

      <Dialog.Root open={failed} onOpenChange={(o) => !o && router.replace(next ? `/login?next=${encodeURIComponent(next)}` : "/login")}>
        <Dialog.Content>
          <Dialog.Title className="flex items-center gap-2"><CircleAlert size={20} className="text-danger" />{COPY.login.failedTitle}</Dialog.Title>
          <Dialog.Description>{COPY.login.failedText}</Dialog.Description>
          <Dialog.Footer>
            <Button variant="secondary" asChild><Link href="/main">{COPY.login.guestShort}</Link></Button>
            <Button asChild><a href={loginHref(next)}>{COPY.login.retry}</a></Button>
          </Dialog.Footer>
        </Dialog.Content>
      </Dialog.Root>
    </AuthShell>
  );
}
