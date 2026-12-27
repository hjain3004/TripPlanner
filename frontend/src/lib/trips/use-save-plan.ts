"use client";

import { useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  appendRevisionAccountTripsTripIdRevisionsPost,
  readSessionPlanningSessionsSessionIdGet,
  saveTripAccountTripsPost,
  type FinalReport,
  type RevisionOut,
  type SessionOut,
  type TripDetailOut,
  type TripSummaryOut,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { failureFrom, unwrap, type ApiFailure } from "@/lib/api/failure";
import { versionToSave } from "@/lib/plan/plan-chat-workspace";
import { planState } from "@/lib/trips/plan-state";
import { readablePlan } from "@/lib/trips/readable-plan";
import { tripKeys, useTrip, useTripVersion, worthRetrying } from "@/lib/trips/use-trips";

const sessionKey = (sessionId: string) => ["workspace", "session", sessionId] as const;

export type SaveState =
  | { phase: "checking" }
  /** The server could not say whether this plan is saved. */
  | { phase: "unknown"; failure: ApiFailure; retry: () => void }
  | { phase: "unsaved" }
  /** `changed`: the plan on screen differs from the version that was saved from it. */
  | { phase: "saved"; tripId: string; changed: boolean };

/**
 * Saves the plan of a guided session. The server keeps the session's own copy of the plan, edits
 * included, and never takes a plan from the page; whether it is saved is likewise read from there.
 */
export function useSavePlan({ sessionId, report, onServerPlan }: {
  sessionId: string | null;
  report: FinalReport;
  /** The plan as the server saved it, when that is not the one on screen (a change made in another tab). */
  onServerPlan: (report: FinalReport) => void;
}) {
  const queryClient = useQueryClient();
  const session = useQuery({
    queryKey: sessionKey(sessionId ?? ""),
    enabled: sessionId !== null,
    retry: worthRetrying,
    queryFn: async () => unwrap(await readSessionPlanningSessionsSessionIdGet({ client: apiClient, path: { session_id: sessionId ?? "" } })),
  });
  const tripId = session.data?.saved_trip_id ?? null;
  const trip = useTrip(tripId ?? "", tripId !== null);
  // Later versions may come from "Update with current rules", which is a different run of the planner.
  const saved = trip.data?.revisions.filter((item) => item.trace_id === report.trace_id).at(-1);
  const version = useTripVersion(tripId ?? "", saved?.revision ?? null);

  // One id per thing being saved, kept until the server has answered, so a retry is the same request.
  const event = useRef<{ what: string; id: string } | null>(null);
  const inFlight = useRef(false);
  const eventId = (what: string) => {
    if (event.current?.what !== what) event.current = { what, id: crypto.randomUUID() };
    return event.current.id;
  };

  const keep = (id: string, revision: RevisionOut) => {
    queryClient.setQueryData(tripKeys.version(id, revision.revision), revision);
    if (planState(revision.report) !== planState(report) && readablePlan(revision.report)) onServerPlan(revision.report as unknown as FinalReport);
  };

  const save = useMutation({
    mutationFn: async (title: string) => {
      if (sessionId === null) throw new Error("only a guided plan can be saved");
      const version = await versionToSave(sessionId, report);
      if (tripId !== null) {
        const revision = unwrap(await appendRevisionAccountTripsTripIdRevisionsPost({
          client: apiClient, headers: csrfHeaders(), path: { trip_id: tripId },
          body: { session_id: sessionId, ...version, client_event_id: eventId(`changes:${tripId}:${planState(report)}`) },
        }));
        keep(tripId, revision);
        await queryClient.invalidateQueries({ queryKey: tripKeys.trip(tripId), exact: true });
        return;
      }
      const created = unwrap(await saveTripAccountTripsPost({
        client: apiClient, headers: csrfHeaders(),
        body: { session_id: sessionId, title: title || null, ...version, client_event_id: eventId(`trip:${title}:${planState(report)}`) },
      }));
      const { revision, computed_at, trace_id, schema_version, is_current_schema, cost } = created.revision;
      keep(created.trip.id, created.revision);
      queryClient.setQueryData<TripDetailOut>(tripKeys.trip(created.trip.id), { ...created.trip, revisions: [{ revision, computed_at, trace_id, schema_version, is_current_schema, cost }] });
      queryClient.setQueryData<TripSummaryOut[]>(tripKeys.list, (list) => list && [created.trip, ...list.filter((item) => item.id !== created.trip.id)]);
      queryClient.setQueryData<SessionOut>(sessionKey(sessionId), (current) => current && { ...current, saved_trip_id: created.trip.id });
    },
    onSuccess: () => {
      event.current = null;
      void queryClient.invalidateQueries({ queryKey: tripKeys.list });
      void queryClient.invalidateQueries({ queryKey: ["workspace", "sessions"] });
    },
    onError: async (error) => {
      const { status, code } = failureFrom(error);
      if (status !== null && status < 500) event.current = null;
      // Saved already, in another tab or by a request whose answer was lost: the session names the trip.
      if (sessionId !== null && code === "SESSION_ALREADY_SAVED") await queryClient.invalidateQueries({ queryKey: sessionKey(sessionId) });
    },
    onSettled: () => { inFlight.current = false; },
  });

  const retry = () => { for (const query of [session, trip, version]) if (query.isError) void query.refetch(); };
  let state: SaveState;
  const lost = [session, trip, version].find((query) => query.isError && (query.data === undefined || (failureFrom(query.error).status ?? 500) < 500));
  if (lost) state = { phase: "unknown", failure: failureFrom(lost.error), retry };
  else if (session.isPending) state = { phase: "checking" };
  else if (tripId === null) state = { phase: "unsaved" };
  else if (trip.isPending || (saved && version.isPending)) state = { phase: "checking" };
  else state = { phase: "saved", tripId, changed: planState(version.data?.report) !== planState(report) };

  const failure: ApiFailure | null = save.isError ? failureFrom(save.error) : null;
  const alreadySaved = failure?.code === "SESSION_ALREADY_SAVED";
  return {
    state,
    pending: save.isPending,
    failure: alreadySaved ? null : failure,
    /** Someone pressed save on a plan that turned out to be saved already. */
    alreadySaved,
    reset: save.reset,
    /** Pressing twice sends one request: the second press finds the first still in flight. */
    save: (title = "", onSaved?: () => void) => {
      if (inFlight.current) return;
      inFlight.current = true;
      save.mutate(title.trim(), {
        onSuccess: onSaved,
        onError: (error) => { if (failureFrom(error).code === "SESSION_ALREADY_SAVED") onSaved?.(); },
      });
    },
  };
}

export type SavePlan = ReturnType<typeof useSavePlan>;
