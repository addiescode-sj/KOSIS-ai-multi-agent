import type { SVGProps } from "react";
import { cn } from "cn";

// The KOSIS icon set (T3-75) replaces lucide-react: one evenodd path per icon on a 24px grid, painted in currentColor.
// Props follow lucide's (`size`, `strokeWidth`) so call sites only change their import; the shapes are solid, so
// `strokeWidth` and `absoluteStrokeWidth` are accepted and ignored. Decorative by default (aria-hidden) unless labelled.
export type IconProps = SVGProps<SVGSVGElement> & {
  size?: number | string;
  strokeWidth?: number | string;
  absoluteStrokeWidth?: boolean;
};
export type KosisIcon = ((props: IconProps) => React.JSX.Element) & { displayName?: string };

export function createIcon(name: string, d: string): KosisIcon {
  function Icon({ size = 24, strokeWidth, absoluteStrokeWidth, className, ...props }: IconProps) {
    void strokeWidth;
    void absoluteStrokeWidth;
    const labelled = props["aria-label"] !== undefined || props["aria-labelledby"] !== undefined;
    return (
      <svg
        xmlns="http://www.w3.org/2000/svg"
        width={size}
        height={size}
        viewBox="0 0 24 24"
        fill="currentColor"
        aria-hidden={labelled ? undefined : true}
        className={cn("kosis-icon", `kosis-icon-${name}`, className)}
        {...props}
      >
        <path fillRule="evenodd" d={d} />
      </svg>
    );
  }
  Icon.displayName = name;
  return Icon;
}
