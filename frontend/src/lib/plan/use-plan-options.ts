"use client";

import { useMemo } from "react";
import { queryOptions, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { findPlacesPlanningPlacesGet, planOptionsPlanningOptionsGet, type PlaceOption, type PlanOptionsOut } from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";

const SEEN = ["workspace", "places-seen"];

const suggested = queryOptions({
  queryKey: ["workspace", "plan-options"],
  staleTime: 5 * 60_000,
  queryFn: async () => unwrap(await planOptionsPlanningOptionsGet({ client: apiClient })),
});

/** Keeps places that were searched for or looked up, so that every screen can name them. */
export function rememberPlaces(client: QueryClient, places: PlaceOption[]) {
  client.setQueryData<PlaceOption[]>(SEEN, (seen = []) => {
    const fresh = places.filter((place) => !seen.some((known) => known.code === place.code));
    return fresh.length > 0 ? [...seen, ...fresh] : seen;
  });
}

const withSeen = (list: PlaceOption[], seen: PlaceOption[]) => [...list, ...seen.filter((place) => !list.some((known) => known.code === place.code))];

type Options = { refetch: () => Promise<unknown>; error: unknown } & (
  | { data: PlanOptionsOut | undefined; isPending: true; isError: false }
  | { data: PlanOptionsOut | undefined; isPending: false; isError: true }
  | { data: PlanOptionsOut; isPending: false; isError: false }
);

/** Places by their codes, kept so that every screen can name them. */
export async function lookUpPlaces(client: QueryClient, codes: string[]): Promise<PlaceOption[]> {
  if (codes.length === 0) return [];
  const { places } = unwrap(await findPlacesPlanningPlacesGet({ client: apiClient, query: { code: codes } }));
  rememberPlaces(client, places);
  return places;
}

/** The cities shown before anybody types. Planning accepts any other place too. */
export const useSuggestions = () => useQuery(suggested);

/**
 * Cards, points programs and places. The places are the suggestions and every other one met so far:
 * picked by name, or named by one of `codes` (a saved trip, a link), which are looked up once.
 */
export function usePlanOptions(codes: readonly (string | null | undefined)[] = []): Options {
  const client = useQueryClient();
  const options = useQuery(suggested);
  const { data: seen } = useQuery<PlaceOption[]>({ queryKey: SEEN, queryFn: () => [], enabled: false, initialData: [], staleTime: Infinity, gcTime: Infinity });
  const known = options.data ? [...options.data.destinations, ...options.data.origins, ...seen] : null;
  const missing = known ? [...new Set(codes)].filter((code): code is string => Boolean(code) && !known.some((place) => place.code === code)).sort().slice(0, 20) : [];
  const names = useQuery({
    queryKey: ["workspace", "place-names", missing],
    enabled: missing.length > 0,
    staleTime: Infinity,
    queryFn: () => lookUpPlaces(client, missing),
  });
  const data = useMemo<PlanOptionsOut | undefined>(
    () => options.data && { ...options.data, origins: withSeen(options.data.origins, seen.filter((place) => place.can_start)), destinations: withSeen(options.data.destinations, seen) },
    [options.data, seen],
  );
  const asked = { refetch: options.refetch, error: options.error };
  if (options.isError) return { ...asked, data, isPending: false, isError: true };
  if (!data || (missing.length > 0 && names.isPending)) return { ...asked, data, isPending: true, isError: false };
  return { ...asked, data, isPending: false, isError: false };
}
