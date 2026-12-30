"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  type ChecklistOut,
  getChecklistAccountTripsTripIdRevisionsRevisionChecklistGet,
  putChecklistAccountTripsTripIdRevisionsRevisionChecklistPut,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";
import { toggled } from "@/components/product/booking-checklist";
import { tripKeys, worthRetrying } from "@/lib/trips/use-trips";

/** The steps ticked on one saved version, kept in the account. */
export function useChecklist(tripId: string, version: number) {
  const queryClient = useQueryClient();
  const path = { trip_id: tripId, revision: version };
  const key = [...tripKeys.version(tripId, version), "checklist"] as const;
  const kept = useQuery({
    queryKey: key,
    retry: worthRetrying,
    queryFn: async () => unwrap(await getChecklistAccountTripsTripIdRevisionsRevisionChecklistGet({ client: apiClient, path })),
  });
  const keep = useMutation({
    // One at a time and in order, so the last tick made is the one that stays.
    scope: { id: key.join("/") },
    mutationFn: async (done: number[]) => unwrap(await putChecklistAccountTripsTripIdRevisionsRevisionChecklistPut({
      client: apiClient, headers: csrfHeaders(), path, body: { done },
    })),
    // Show what is really kept instead of a tick that was lost.
    onError: () => queryClient.invalidateQueries({ queryKey: key }),
  });
  return {
    done: kept.data?.done,
    /** Shown at once and worked out from the latest ticks, so quick presses never undo each other. */
    onToggle: (step: number) => {
      const done = toggled(queryClient.getQueryData<ChecklistOut>(key)?.done ?? [], step);
      void queryClient.cancelQueries({ queryKey: key });
      queryClient.setQueryData<ChecklistOut>(key, { revision: version, done });
      keep.mutate(done);
    },
    problem: keep.isError ? "Your last change was not saved. Try it again."
      : kept.isError ? "Your ticks could not be loaded." : undefined,
    onRetry: kept.isError ? () => void kept.refetch() : undefined,
  };
}
