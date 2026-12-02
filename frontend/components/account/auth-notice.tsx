import { CircleAlert } from "@/components/icons";
import { COPY } from "@/lib/copy";

// /auth/me failed on the server side: say so; asking still works (as a guest-like turn without the account)
export function AuthNotice({ message }: { message: string }) {
  return (
    <p role="status" className="flex items-start gap-2 rounded-xl bg-warning-wash p-3 text-[13px] leading-relaxed text-warning">
      <CircleAlert size={15} className="mt-0.5 shrink-0" />
      {COPY.account.authNotice(message)}
    </p>
  );
}
