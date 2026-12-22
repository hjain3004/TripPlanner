"use client";

import { useQuery } from "@tanstack/react-query";
import { planOptionsPlanningOptionsGet } from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";

/** Cities, cards and points programs planning accepts. They change with a deploy, not a visit. */
export function usePlanOptions() {
  return useQuery({
    queryKey: ["workspace", "plan-options"],
    staleTime: 5 * 60_000,
    queryFn: async () => unwrap(await planOptionsPlanningOptionsGet({ client: apiClient })),
  });
}
