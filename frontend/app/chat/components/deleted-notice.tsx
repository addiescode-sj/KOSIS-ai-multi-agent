import { CircleCheck } from "@/components/icons";
import { COPY } from "@/lib/copy";

// Shown on the /chat list after a conversation was deleted
export function DeletedNotice() {
  return (
    <div role="status" className="flex items-center gap-3 rounded-xl border border-success/40 bg-success-wash px-4 py-3 text-sm text-success">
      <CircleCheck size={18} />{COPY.list.deleted}
    </div>
  );
}
