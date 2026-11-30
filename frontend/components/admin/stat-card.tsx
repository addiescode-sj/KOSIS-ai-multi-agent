import { MessageSquare, ShieldX, Target, ThumbsUp, TrendingDown, TrendingUp, type LucideIcon } from "lucide-react";
import { cn } from "cn";

import { numberPart, signed } from "@/lib/admin/format";
import type { StatKey, StatView } from "@/lib/admin/view";

import { CountNumber } from "./count-number";

const ICON: Record<StatKey, LucideIcon> = {
  questions: MessageSquare,
  refusal_rate: ShieldX,
  accuracy: Target,
  thumbs_up_rate: ThumbsUp,
};

// One headline number. The arrow follows the sign of the change, the color whether that change is good. A number with
// no stored source reads "데이터 없음"; no range before means no change shown.
export function StatCard({ stat }: { stat: StatView }) {
  const Icon = ICON[stat.key];
  const Arrow = (stat.delta ?? 0) < 0 ? TrendingDown : TrendingUp;
  const tone = stat.good ? "text-emerald-600" : "text-red-500";
  return (
    <div className="min-w-40 flex-1 bg-card p-4 md:p-5">
      <span className="flex size-9 items-center justify-center rounded-full border border-brand-100 bg-brand-50 text-brand-600">
        <Icon size={16} />
      </span>
      <p className="mt-3 text-[13px] text-sub">{stat.label}</p>
      {stat.value == null ? (
        <p className="mt-1 text-[28px] font-semibold tracking-tight text-mute">데이터 없음</p>
      ) : (
        <p className="mt-1 text-[28px] font-semibold tracking-tight"><CountNumber part={numberPart(stat.value, stat.unit)} unit={stat.unit} /></p>
      )}
      <p className="mt-1 flex items-center gap-1 text-xs">
        {stat.delta != null && (
          <>
            <Arrow size={13} className={tone} />
            <span className={cn("font-medium", tone)}>{signed(stat.delta, stat.deltaUnit)}</span>
          </>
        )}
        <span className="text-mute">{stat.note}</span>
      </p>
    </div>
  );
}
