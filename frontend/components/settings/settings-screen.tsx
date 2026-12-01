"use client";

import { ExternalLink, LogOut, UserX } from "@/components/icons";
import { useState } from "react";

import { AuthNotice } from "@/components/account/auth-notice";
import { KakaoMark } from "@/components/account/kakao-mark";
import { LOGIN_PROMPT, LoginPrompt, LoginPromptLayout } from "@/components/account/login-prompt";
import { LogoutDialog } from "@/components/account/logout-dialog";
import { useMember } from "@/components/account/use-member";
import { WithdrawDialog } from "@/components/account/withdraw-dialog";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { notifySettings, RETENTION_DAYS } from "@/lib/account/settings";
import { useNotifySettings } from "@/lib/account/use-settings";
import { useUpdateAccount } from "@/lib/account/use-update-account";
import { useAuth } from "@/lib/auth/use-me";
import type { Me } from "@/lib/auth/schemas";

import { LocalBadge } from "./local-badge";
import { ProfileSection } from "./profile-section";
import { ReadOnlyField } from "./read-only-field";
import { Row } from "./row";
import { Section } from "./section";
import { SettingSwitch } from "./setting-switch";
import { COPY } from "@/lib/copy";

const setNotify = notifySettings.update;

// `/settings` (prototype Profile): the Kakao account (nickname, email only when sent) and the settings kept on the
// account; the notification switches stay in this browser and are marked so.
export function SettingsScreen() {
  const auth = useAuth();
  const member = useMember();
  const notify = useNotifySettings();
  const update = useUpdateAccount();
  const [modal, setModal] = useState<"logout" | "withdraw" | null>(null);

  if (!member) {
    return (
      <AppShell title={COPY.settings.title}>
        <LoginPrompt
          layout={LoginPromptLayout.CARD}
          title={COPY.settings.loginRequired}
          message={LOGIN_PROMPT.SETTINGS}
          notice={auth.status === "error" && <AuthNotice message={auth.message} />}
        />
      </AppShell>
    );
  }

  const { me } = member;
  return (
    <AppShell title={COPY.settings.title} sub={COPY.settings.sub}>
      <div className="mx-auto max-w-3xl space-y-5">
        <ProfileSection me={me} />

        <Section id="kakao" title={COPY.settings.kakao.title} desc={COPY.settings.kakao.desc}>
          <div className="flex items-center gap-3 rounded-xl border border-line p-4">
            <span className="flex size-10 items-center justify-center rounded-full bg-kakao"><KakaoMark /></span>
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{COPY.settings.kakao.name}</p>
              <p className="text-xs text-mute">{COPY.settings.kakao.connected}</p>
            </div>
            <a href="https://accounts.kakao.com" target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-[13px] font-medium text-brand-fg hover:underline">
              {COPY.settings.kakao.manage}<ExternalLink size={13} />
            </a>
          </div>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <ReadOnlyField label={COPY.settings.kakao.nickname} value={me.nickname} />
            <ReadOnlyField label={COPY.settings.kakao.email} value={me.email ?? COPY.settings.kakao.noEmail} missing={!me.email} />
          </div>
        </Section>

        <Section id="notifications" title={COPY.settings.notify.title} desc={<>{COPY.settings.notify.desc}<LocalBadge /></>}>
          <Row label={COPY.settings.notify.done} hint={COPY.settings.notify.doneHint}>
            <SettingSwitch label={COPY.settings.notify.done} checked={notify.notifyDone} onChange={(v) => setNotify({ notifyDone: v })} />
          </Row>
          <Row label={COPY.settings.notify.news} hint={COPY.settings.notify.newsHint} last>
            <SettingSwitch label={COPY.settings.notify.news} checked={notify.notifyNotice} onChange={(v) => setNotify({ notifyNotice: v })} />
          </Row>
        </Section>

        <Section id="history" title={COPY.settings.history.title} desc={COPY.settings.history.desc}>
          <Row label={COPY.settings.history.save} hint={me.save_history ? COPY.settings.history.saveOn : COPY.settings.history.saveOff}>
            <SettingSwitch label={COPY.settings.history.save} checked={me.save_history} onChange={(v) => update.mutate({ save_history: v })} />
          </Row>
          <Row label={COPY.settings.history.auto} hint={COPY.settings.history.autoHint} last>
            <select
              aria-label={COPY.settings.history.auto}
              value={me.retention_days}
              disabled={update.isPending}
              onChange={(e) => update.mutate({ retention_days: Number(e.target.value) as Me["retention_days"] })}
              className="h-10 rounded-lg border border-line bg-surface px-3 text-sm outline-none focus:border-brand-500 focus:ring-4 focus:ring-brand-fg/70 disabled:bg-canvas disabled:text-mute"
            >
              {RETENTION_DAYS.map((d) => <option key={d} value={d}>{COPY.settings.history.days(d)}</option>)}
            </select>
          </Row>
          {update.error && <p role="alert" className="mt-3 text-[13px] text-danger">{update.error.message}</p>}
        </Section>

        <Section id="session" title={COPY.settings.session.title}>
          <Row label={COPY.settings.session.logout} hint={COPY.settings.session.hint} last>
            <Button variant="secondary" onClick={() => setModal("logout")}><LogOut />{COPY.account.logout}</Button>
          </Row>
        </Section>

        <Section id="withdraw" title={COPY.settings.withdraw.title} danger desc={COPY.settings.withdraw.desc}>
          <Button variant="destructive-outline" onClick={() => setModal("withdraw")}><UserX />{COPY.settings.withdraw.title}</Button>
        </Section>
      </div>
      <LogoutDialog open={modal === "logout"} onOpenChange={(o) => setModal(o ? "logout" : null)} />
      <WithdrawDialog open={modal === "withdraw"} onOpenChange={(o) => setModal(o ? "withdraw" : null)} provider={COPY.withdraw.provider} />
    </AppShell>
  );
}
