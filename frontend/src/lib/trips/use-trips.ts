"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  deleteTripAccountTripsTripIdDelete,
  getRevisionAccountTripsTripIdRevisionsRevisionGet,
  getTripAccountTripsTripIdGet,
  listTripsAccountTripsGet,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { failureFrom, unwrap } from "@/lib/api/failure";

export const tripKeys = {
  all: ["trips"] as const,
  list: ["trips", "list"] as const,
  trip: (tripId: string) => ["trips", "trip", tripId] as const,
  version: (tripId: string, version: number) => ["trips", "trip", tripId, "version", version] as const,
};

/** A missing trip or an expired sign-in will not fix itself; a busy server might. */
export function worthRetrying(count: number, error: unknown): boolean {
  const { status } = failureFrom(error);
  return count < 2 && (status === null || status >= 500);
}

export function useTrips(enabled = true) {
  return useQuery({
    queryKey: tripKeys.list,
    enabled,
    retry: worthRetrying,
    queryFn: async () => unwrap(await listTripsAccountTripsGet({ client: apiClient })),
  });
}

export function useTrip(tripId: string, enabled = true) {
  return useQuery({
    queryKey: tripKeys.trip(tripId),
    enabled,
    retry: worthRetrying,
    queryFn: async () => unwrap(await getTripAccountTripsTripIdGet({ client: apiClient, path: { trip_id: tripId } })),
  });
}

/** A saved version never changes, so it is read once. */
export function useTripVersion(tripId: string, version: number | null) {
  return useQuery({
    queryKey: tripKeys.version(tripId, version ?? 0),
    enabled: version !== null,
    staleTime: Infinity,
    retry: worthRetrying,
    queryFn: async () => unwrap(await getRevisionAccountTripsTripIdRevisionsRevisionGet({
      client: apiClient, path: { trip_id: tripId, revision: version ?? 0 },
    })),
  });
}

export function useDeleteTrip() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { tripId: string; clientEventId: string }) => {
      unwrap(await deleteTripAccountTripsTripIdDelete({
        client: apiClient, headers: csrfHeaders(), path: { trip_id: vars.tripId }, query: { client_event_id: vars.clientEventId },
      }));
    },
    onSuccess: (_data, { tripId }) => {
      queryClient.removeQueries({ queryKey: tripKeys.trip(tripId) });
      // Deleting a trip also removes the answers it was planned from.
      void queryClient.invalidateQueries({ queryKey: ["workspace", "sessions"] });
      return queryClient.invalidateQueries({ queryKey: tripKeys.list });
    },
  });
}
