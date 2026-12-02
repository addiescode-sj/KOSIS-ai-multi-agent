import type { Me } from "../auth/schemas.ts";
import type { AvatarColor } from "../../types/account.ts";

// The settings screen. Name, color and history are on the account (GET / PATCH /auth/me).
export const NAME_MAX = 20;
export const AVATAR_COLORS: Record<AvatarColor, string> = {
  blue: "bg-brand-100 text-accent-fg",
  green: "bg-success-wash text-success",
  amber: "bg-warning-wash text-warning",
  rose: "bg-danger-wash text-danger",
  slate: "bg-surface-2 text-sub",
};
export const RETENTION_DAYS: Me["retention_days"][] = [90, 30];

// The name shown in the app: the chosen display name, else the Kakao nickname
export function nameOf(me: Pick<Me, "display_name" | "nickname">): string {
  return me.display_name?.trim() || me.nickname;
}

// A display name the form may save: trimmed, 1..NAME_MAX characters
export function validName(name: string): boolean {
  const n = [...name.trim()].length;
  return n > 0 && n <= NAME_MAX;
}
