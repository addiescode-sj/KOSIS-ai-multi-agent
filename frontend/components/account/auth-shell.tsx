import { ChartNoAxesColumn, type KosisIcon } from "@/components/icons";
import type { ReactNode } from "react";
import { cn } from "cn";

// The centered card of the login, logged-out and withdrawn screens (prototype Auth Shell)
export function AuthShell({ icon: Icon = ChartNoAxesColumn, tone = "bg-brand-600 text-white", children }: {
  icon?: KosisIcon;
  tone?: string;
  children: ReactNode;
}) {
  return (
    <main className="flex min-h-dvh items-center justify-center bg-canvas p-6">
      <div className="w-full max-w-[420px] glass rounded-2xl p-10 text-center">
        <span className={cn("mx-auto flex size-12 items-center justify-center rounded-full", tone)}>
          <Icon size={22} strokeWidth={2.25} />
        </span>
        {children}
      </div>
    </main>
  );
}
