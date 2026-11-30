"use client";

import { usePathname } from "next/navigation";
import { cn } from "cn";

import { loginHref } from "@/lib/auth/login-href";

import { KakaoMark } from "./kakao-mark";
import { COPY } from "@/lib/copy";

const SIZES = {
  sm: "h-9 rounded-lg px-3.5 text-[13px]",
  md: "h-9 w-full rounded-lg text-[13px]",
  lg: "h-12 w-full rounded-xl text-[15px]",
};

// A plain link on purpose: GET /auth/kakao/login answers with a redirect to Kakao's consent screen (contract 6장)
export function KakaoLoginButton({ size = "md", next, children = COPY.account.kakaoLogin, className }: {
  size?: keyof typeof SIZES;
  next?: string | null; // the page to come back to; default: this one
  children?: React.ReactNode;
  className?: string;
}) {
  const pathname = usePathname();
  return (
    <a
      href={loginHref(next ?? pathname)}
      className={cn("flex items-center justify-center gap-2 bg-kakao font-semibold text-on-kakao hover:brightness-95", SIZES[size], className)}
    >
      <KakaoMark />
      {children}
    </a>
  );
}
