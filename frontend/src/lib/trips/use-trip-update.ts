"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { rerunStatusAccountTripsTripIdRerunsJobIdGet, startRerunAccountTripsTripIdRerunsPost } from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { failureFrom, unwrap, type ApiFailure } from "@/lib/api/failure";
import { tripKeys } from "@/lib/trips/use-trips";

const POLL_MS = 1200;

export type TripUpdate =
  | { phase: "idle" }
  | { phase: "working"; stage: string | null }
  | { phase: "done"; version: number }
  | { phase: "stopped"; code: string; message: string }
  | { phase: "refused"; failure: ApiFailure };

/**
 * Plans a saved trip again and follows it to the end. `jobId` lives in the page address, so a
 * reload carries on watching the same update instead of starting another.
 */
export function useTripUpdate({ tripId, jobId, onStarted, onFinished }: {
  tripId: string;
  jobId: string | null;
  onStarted: (jobId: string) => void;
  onFinished: (version: number) => void;
}) {
  const queryClient = useQueryClient();
  // Kept until the server has answered, so a retry after a lost connection is the same request.
  const eventId = useRef<string | null>(null);
  const [outcome, setOutcome] = useState<{ jobId: string; update: TripUpdate } | null>(null);

  const start = useMutation({
    mutationFn: async () => {
      eventId.current ??= crypto.randomUUID();
      return unwrap(await startRerunAccountTripsTripIdRerunsPost({
        client: apiClient, headers: csrfHeaders(), path: { trip_id: tripId }, body: { client_event_id: eventId.current },
      }));
    },
    onSuccess: ({ job_id }) => { eventId.current = null; setOutcome(null); onStarted(job_id); },
    onError: (error) => {
      const { status } = failureFrom(error);
      if (status !== null && status < 500) eventId.current = null;
    },
  });

  const watching = jobId !== null && outcome?.jobId !== jobId;
  const job = useQuery({
    queryKey: ["trips", "update", tripId, jobId],
    enabled: watching,
    gcTime: 0,
    retry: (count, error) => count < 5 && (failureFrom(error).status ?? 500) >= 500,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return query.state.status === "error" || (status && status !== "queued" && status !== "running") ? false : POLL_MS;
    },
    queryFn: async () => unwrap(await rerunStatusAccountTripsTripIdRerunsJobIdGet({
      client: apiClient, path: { trip_id: tripId, job_id: jobId ?? "" },
    })),
  });

  const finish = useRef(onFinished);
  useEffect(() => { finish.current = onFinished; });
  const data = job.data;
  useEffect(() => {
    if (!watching || jobId === null || !data || data.status === "queued" || data.status === "running") return;
    const version = data.revision;
    if (data.status === "complete" && version != null) {
      void queryClient.invalidateQueries({ queryKey: tripKeys.list });
      void queryClient.invalidateQueries({ queryKey: tripKeys.trip(tripId), exact: true }).then(() => {
        setOutcome({ jobId, update: { phase: "done", version } });
        finish.current(version);
      });
      return;
    }
    const update: TripUpdate = data.status === "needs_clarification"
      ? { phase: "stopped", code: "NEEDS_DETAILS", message: "" }
      : { phase: "stopped", code: data.error?.code ?? "UNKNOWN", message: data.error?.message ?? "" };
    void Promise.resolve().then(() => setOutcome({ jobId, update }));
  }, [watching, jobId, data, queryClient, tripId]);

  let update: TripUpdate = { phase: "idle" };
  const started = start.data?.job_id;
  // Between the server's answer and the address naming the job, it is already working.
  const settling = started !== undefined && started !== jobId && outcome?.jobId !== started;
  if (start.isPending || settling) update = { phase: "working", stage: null };
  else if (start.isError) update = { phase: "refused", failure: failureFrom(start.error) };
  else if (outcome) update = outcome.update;
  else if (watching && job.isError) {
    const failure = failureFrom(job.error);
    update = failure.status === 404 ? { phase: "idle" } : { phase: "refused", failure };
  } else if (watching) update = { phase: "working", stage: data?.stage ?? null };

  return { update, start: () => { if (!start.isPending) start.mutate(); }, dismiss: start.reset };
}
