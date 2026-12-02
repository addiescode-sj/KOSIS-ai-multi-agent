import { UserX } from "@/components/icons";
import Link from "next/link";

import { AuthShell } from "@/components/account/auth-shell";
import { Button } from "@/components/ui/button";
import { COPY } from "@/lib/copy";

// Reached only after DELETE /auth/me succeeded (components/account/withdraw-dialog)
export default function Page() {
  return (
    <AuthShell icon={UserX} tone="bg-surface-2 text-sub">
      <h1 className="mt-5 text-xl font-semibold">{COPY.withdraw.doneTitle}</h1>
      <p className="mt-2 text-sm leading-relaxed text-sub">
        {COPY.withdraw.doneText[0]}<br />{COPY.withdraw.doneText[1]}
      </p>
      <Button asChild size="lg" className="mt-7 w-full"><Link href="/">{COPY.withdraw.home}</Link></Button>
    </AuthShell>
  );
}
