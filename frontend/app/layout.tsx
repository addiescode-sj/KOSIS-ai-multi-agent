import type { Metadata } from "next";
import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";
import "./globals.css";

import { AuthHydration } from "@/components/account/auth-hydration";

import { Providers } from "./providers";
import { COPY } from "@/lib/copy";

export const metadata: Metadata = {
  title: COPY.app.name,
  description: COPY.app.description,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className="h-full">
      <head>
        {/* D2Coding (naver/d2-coding-font), served by jsDelivr: one face for both font-sans and font-mono (globals.css) */}
        <link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/joungkyun/font-d2coding@1.3.2/d2coding.css" />
      </head>
      <body className="min-h-full">
        <Providers>
          {/* the login is read per request (cookies), so every page streams behind this boundary */}
          <Suspense fallback={<RouteLoading />}>
            <AuthHydration>{children}</AuthHydration>
          </Suspense>
        </Providers>
      </body>
    </html>
  );
}
