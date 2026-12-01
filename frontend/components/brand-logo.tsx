import { COPY } from "@/lib/copy";

// The KOSIS logo (symbol + wordmark, public/logo/kosis-horizontal-color.svg, 722×271). A plain <img>: an SVG gains
// nothing from next/image's optimizer, and this keeps the image code out of the pages' JS. Height sets the size.
export function BrandLogo({ height = 32, className }: { height?: number; className?: string }) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- static SVG, see above
    <img
      src="/logo/kosis-horizontal-color.svg"
      alt={COPY.app.name}
      width={Math.round((height * 722) / 271)}
      height={height}
      className={className}
    />
  );
}
