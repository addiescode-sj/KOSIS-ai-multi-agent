import { ArrowUpRight } from "@/components/icons";
import Link from "next/link";

import { BrandLogo } from "@/components/brand-logo";
import { Button } from "@/components/ui/button";
import { COPY } from "@/lib/copy";

// The landing page's top bar (T3-75): the logo and the way into the service.
export function LandingHeader() {
  const t = COPY.landing;
  return (
    <header className="relative z-20 flex h-[72px] items-center justify-between border-b border-line bg-surface/90 px-5 backdrop-blur md:px-[4vw]">
      <a href="#top" className="flex items-center">
        <BrandLogo height={34} />
      </a>
      <Button variant="secondary" size="sm" asChild>
        <Link href="/main">
          {t.ask} <ArrowUpRight />
        </Link>
      </Button>
    </header>
  );
}
