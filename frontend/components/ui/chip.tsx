import type { ComponentProps } from "react";
import { cn } from "cn";

export function Chip({ active, className, ...props }: ComponentProps<"button"> & { active?: boolean }) {
  return (
    <button
      type="button"
      className={cn(
        "h-8 max-w-full cursor-pointer truncate rounded-full border px-3.5 text-[13px] font-medium transition-[color,background-color,border-color,box-shadow] outline-none focus-visible:outline-2 focus-visible:outline-solid focus-visible:outline-offset-2 focus-visible:outline-brand-fg disabled:cursor-default",
        active ? "border-brand-500 bg-brand-600 text-white shadow-glow-sm" : "border-line bg-surface/60 text-sub hover:border-brand-fg hover:text-ink hover:shadow-glow-sm",
        className,
      )}
      {...props}
    />
  );
}
