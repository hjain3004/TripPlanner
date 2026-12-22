"use client";

import { useQuery } from "@tanstack/react-query";
import { getJobStatusPlanJobIdGet, sessionJobPlanningSessionsSessionIdJobGet, type PlanJobStatus } from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { failureFrom, unwrap } from "@/lib/api/failure";
import { parsePlanJobStatus } from "@/lib/api/schemas";

/** Which plan the address bar names: one from the guided questions, or one from the quick form. */
export type PlanSource = { kind: "session"; id: string } | { kind: "job"; id: string };

const POLL_MS = 1200;
export const planJobKey = (source: PlanSource) => ["workspace", "job", source.kind, source.id] as const;

export function usePlanJob(source: PlanSource) {
  return useQuery<PlanJobStatus>({
    queryKey: planJobKey(source),
    // A finished plan does not change by itself, and edits must not be replaced underneath.
    staleTime: Infinity,
    refetchOnWindowFocus: false,
    retry: (count, error) => {
      const { status, code } = failureFrom(error);
      return count < 3 && (status === null ? code === "network" : status >= 500);
    },
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return query.state.status !== "error" && (status === "queued" || status === "running") ? POLL_MS : false;
    },
    queryFn: async () => parsePlanJobStatus(unwrap(source.kind === "session"
      ? await sessionJobPlanningSessionsSessionIdJobGet({ client: apiClient, path: { session_id: source.id } })
      : await getJobStatusPlanJobIdGet({ client: apiClient, path: { job_id: source.id } }))),
  });
}
