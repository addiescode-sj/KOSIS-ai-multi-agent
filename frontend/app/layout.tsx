import type { Metadata } from "next";
import { JetBrains_Mono } from "next/font/google";
import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";
import "./globals.css";

import { AuthHydration } from "@/components/account/auth-hydration";

import { Providers } from "./providers";
import { COPY } from "@/lib/copy";

// The mono face (figures, blueprint labels): self-hosted by next/font at build time, exposed as --font-jetbrains for
// the --font-mono token (globals.css)
const jetbrainsMono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains", display: "swap" });

export const metadata: Metadata = {
  title: COPY.app.name,
  description: COPY.app.description,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className={`h-full ${jetbrainsMono.variable}`}>
      <head>
        {/* Pretendard (prototype font), served by jsDelivr */}
        <link
          rel="stylesheet"
          href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css"
        />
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
