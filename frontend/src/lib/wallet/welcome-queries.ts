"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  patchWalletEntryAccountWalletEntryIdPatch,
  postWelcomeStatusAccountWalletEntryIdWelcomeStatusPost,
  type WalletEntryOut,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";
import { worthRetrying } from "@/lib/trips/use-trips";

export interface WelcomeQuestion {
  tripId: string;
  revision: number;
  /** Null when the traveler did not say. Never turned into zero. */
  spentMinor: number | null;
}

/** The entry's version is part of the key, so a new opening date asks again by itself. */
export function useWelcomeStatus(entry: Pick<WalletEntryOut, "id" | "version">, question: WelcomeQuestion) {
  return useQuery({
    queryKey: ["welcome-status", entry.id, entry.version, question],
    retry: worthRetrying,
    queryFn: async () => unwrap(await postWelcomeStatusAccountWalletEntryIdWelcomeStatusPost({
      client: apiClient,
      headers: csrfHeaders(),
      path: { entry_id: entry.id },
      body: { trip_id: question.tripId, revision: question.revision, prior_qualifying_spend_minor: question.spentMinor },
    })),
  });
}

export function useSaveOpenedOn(entry: Pick<WalletEntryOut, "id" | "version">) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (openedOn: string) => unwrap(await patchWalletEntryAccountWalletEntryIdPatch({
      client: apiClient,
      headers: csrfHeaders(),
      path: { entry_id: entry.id },
      body: { expected_version: entry.version, opened_on: openedOn, client_event_id: crypto.randomUUID() },
    })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["wallet"] }),
  });
}
