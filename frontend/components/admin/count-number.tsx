"use client";

import { CountUp } from "@/components/motion/count-up";
import type { CountTarget } from "@/lib/motion/count-up";

// An operator number counting up from 0 when it first comes into view (T3-74, the count-up of T3-64): its number part
// (lib/admin/format numberPart / secPart) counts, the unit stays. The last frame is the text shown before.
// Counts once: the home screen's refresh every minute shows a new value at once; a new filter is a new screen.
export function CountNumber({ part, unit }: { part: CountTarget; unit: string }) {
  return (
    <>
      <CountUp target={part} live />
      {unit}
    </>
  );
}
