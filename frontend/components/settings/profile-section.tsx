"use client";

import { Check, CircleCheck, RotateCcw } from "@/components/icons";
import { useCallback, useState } from "react";
import { cn } from "cn";

import { Avatar } from "@/components/account/avatar";
import { Button } from "@/components/ui/button";
import { AVATAR_COLORS, NAME_MAX, nameOf, validName } from "@/lib/account/settings";
import { useUpdateAccount } from "@/lib/account/use-update-account";
import type { Me } from "@/lib/auth/schemas";
import type { AvatarColor } from "@/types/account";

import { Section } from "./section";
import { COPY } from "@/lib/copy";

const COLOR_NAMES: Record<AvatarColor, string> = COPY.settings.profile.colors;

export function ProfileSection({ me }: { me: Me }) {
  const nickname = me.nickname;
  const update = useUpdateAccount();
  const savedName = nameOf(me);
  const [name, setName] = useState(savedName);
  const [color, setColor] = useState(me.color);
  // Every edit clears the last save's outcome ("저장했습니다" or the error): the notice belongs to that save only.
  const { reset } = update;
  const editName = useCallback((v: string) => { reset(); setName(v); }, [reset]);
  const editColor = useCallback((c: AvatarColor) => { reset(); setColor(c); }, [reset]);
  const revert = useCallback(() => { reset(); setName(savedName); setColor(me.color); }, [reset, savedName, me.color]);

  const trimmed = name.trim();
  const dirty = trimmed !== savedName || color !== me.color;
  const invalid = !validName(name);
  const saved = update.isSuccess && !dirty;

  function save() {
    update.mutate({ display_name: trimmed === nickname ? null : trimmed, color }, { onSuccess: () => setName(trimmed) });
  }

  return (
    <Section
      id="profile"
      title={COPY.settings.profile.title}
      desc={COPY.settings.profile.desc}
    >
      <div className="flex items-start gap-6">
        <Avatar name={trimmed || nickname} color={color} size="lg" />
        <div className="min-w-0 flex-1 space-y-5">
          <label className="block">
            <span className="mb-1.5 flex justify-between text-[13px] font-medium">
              <span>{COPY.settings.profile.name}</span>
              <span className="font-normal text-mute">{name.length}/{NAME_MAX}</span>
            </span>
            <input
              value={name}
              maxLength={NAME_MAX}
              onChange={(e) => editName(e.target.value)}
              aria-invalid={invalid}
              className={cn(
                "h-10 w-full rounded-lg border bg-surface px-3 text-sm outline-none focus:ring-4",
                invalid ? "border-danger/60 focus:ring-danger/40" : "border-line focus:border-brand-500 focus:ring-brand-fg/70",
              )}
            />
            {invalid ? (
              <span className="mt-1.5 block text-xs text-danger">{COPY.settings.profile.nameRequired}</span>
            ) : (
              <button type="button" onClick={() => editName(nickname)} className="mt-1.5 inline-flex cursor-pointer items-center gap-1 text-xs text-sub hover:text-brand-fg">
                <RotateCcw size={12} />{COPY.settings.profile.resetName(nickname)}
              </button>
            )}
          </label>
          <div>
            <p className="mb-2 text-[13px] font-medium">{COPY.settings.profile.color}</p>
            <div role="radiogroup" aria-label={COPY.settings.profile.color} className="flex gap-2.5">
              {(Object.keys(AVATAR_COLORS) as AvatarColor[]).map((k) => (
                <button
                  key={k}
                  type="button"
                  role="radio"
                  aria-checked={color === k}
                  aria-label={COPY.settings.profile.colorLabel(COLOR_NAMES[k])}
                  onClick={() => editColor(k)}
                  className={cn("flex size-8 cursor-pointer items-center justify-center rounded-full ring-offset-2", AVATAR_COLORS[k], color === k && "ring-2 ring-brand-600")}
                >
                  {color === k && <Check size={15} strokeWidth={3} />}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>
      <div className="mt-6 flex items-center justify-end gap-3 border-t border-line pt-5">
        {update.error && <span role="alert" className="mr-auto text-[13px] text-danger">{update.error.message}</span>}
        {saved && (
          <span role="status" className="mr-auto inline-flex items-center gap-1.5 text-[13px] text-success"><CircleCheck size={15} />{COPY.settings.profile.saved}</span>
        )}
        <Button variant="secondary" disabled={!dirty} onClick={revert}>{COPY.settings.profile.cancel}</Button>
        <Button disabled={!dirty || invalid || update.isPending} onClick={save}>{COPY.settings.profile.save}</Button>
      </div>
    </Section>
  );
}
