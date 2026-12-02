import { cn } from "cn";

// The one loading state of every screen: three brand dots bouncing in turn, centered in the content area.
// `label` is read by screen readers only (role="status"); motion stops under prefers-reduced-motion (globals.css).
export function DotLoader({ label, className }: { label: string; className?: string }) {
  return (
    <div role="status" className={cn("flex items-center justify-center py-16", className)}>
      <span aria-hidden className="flex items-center gap-2">
        {[0, 1, 2].map((i) => (
          // negative delays: the wave is already running on the first frame, so even a 250ms flash shows motion
          <span key={i} className="dot-loader size-2.5 rounded-full bg-brand-600" style={{ animationDelay: `${(i - 2) * 160}ms` }} />
        ))}
      </span>
      <span className="sr-only">{label}</span>
    </div>
  );
}
