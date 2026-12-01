"use client";

import { ChevronRight, LogOut } from "@/components/icons";
import Link from "next/link";
import { useState } from "react";

import { Avatar } from "./avatar";
import { LogoutDialog } from "./logout-dialog";
import { useMember } from "./use-member";
import { COPY } from "@/lib/copy";

// Sidebar footer for a member: name → settings, and logout
export function AccountCard() {
  const member = useMember();
  const [logout, setLogout] = useState(false);
  if (!member) return null;
  return (
    <div className="rounded-xl bg-canvas p-3">
      <Link href="/settings" title={COPY.account.editProfile} className="group flex items-center gap-3 rounded-lg p-1 hover:bg-surface">
        <Avatar name={member.name} color={member.color} />
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium group-hover:text-accent-fg">{member.name}</p>
          <p className="text-xs text-mute">{COPY.account.editProfile}</p>
        </div>
        <ChevronRight size={16} className="text-mute group-hover:text-brand-fg" />
      </Link>
      <button
        type="button"
        onClick={() => setLogout(true)}
        className="mt-2.5 flex h-8 w-full cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-line bg-surface text-[13px] font-medium text-ink hover:bg-surface-2"
      >
        <LogOut size={14} />{COPY.account.logout}
      </button>
      <LogoutDialog open={logout} onOpenChange={setLogout} />
    </div>
  );
}
