import { Suspense } from "react";

import { RouteLoading } from "@/components/route-loading";

import { LoginScreen } from "@/components/account/login-screen";

export default function Page() {
  return (
    <Suspense fallback={<RouteLoading />}>
      <LoginScreen />
    </Suspense>
  );
}
