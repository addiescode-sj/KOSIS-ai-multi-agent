import { LogOut } from "@/components/icons";
import Link from "next/link";

import { AuthShell } from "@/components/account/auth-shell";
import { KakaoLoginButton } from "@/components/account/kakao-login-button";
import { COPY } from "@/lib/copy";

export default function Page() {
  return (
    <AuthShell icon={LogOut} tone="bg-brand-50 text-brand-fg">
      <h1 className="mt-5 text-xl font-semibold">{COPY.logout.done}</h1>
      <p className="mt-2 text-sm text-sub">{COPY.logout.text}</p>
      <KakaoLoginButton size="lg" className="mt-7">{COPY.logout.again}</KakaoLoginButton>
      <Link href="/main" className="mt-5 inline-block text-sm font-medium text-sub hover:text-ink">{COPY.login.guest}</Link>
    </AuthShell>
  );
}
