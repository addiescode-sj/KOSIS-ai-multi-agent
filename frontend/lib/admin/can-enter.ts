import { queryOptions } from "@tanstack/react-query";
import { z } from "zod";

import { request, type ApiResult } from "../backend/request.ts";
import { queryKeys } from "../query/keys.ts";

// May this member enter the operator screens (T3-89)? Decides only whether a link shows: frontend/proxy.ts and the
// operator app check the operator themselves. Read by the browser from the operator app on the same origin.

export const CanEnter = z.object({ operator: z.boolean() });

/** Only a clear yes shows the link: an older operator app (404), an HTML answer, an outage or no answer is a no. */
export const canEnterFrom = (res: ApiResult<z.output<typeof CanEnter>>): boolean => res.ok && res.data.operator;

export function canEnterQuery() {
  return queryOptions({
    queryKey: queryKeys.operator,
    queryFn: async ({ signal }) => {
      const res = await request("/admin/api/can-enter", {
        responseSchema: CanEnter, signal, init: { redirect: "manual", credentials: "same-origin" },
      });
      if (!res.ok && res.code === "aborted") throw new Error(res.message); // a cancelled query is not a no
      return canEnterFrom(res);
    },
    staleTime: 5 * 60_000,
    retry: false,
  });
}
