"use client";

import { useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import {
  getWalletProjectionAccountWalletProjectionGet, postAdvisorAskAdvisorAskPost, postAdvisorDealsAdvisorDealsPost,
  postHotelArbitrageAdvisorHotelArbitragePost, type HotelArbitrageOption,
} from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { ApiError, unwrap } from "@/lib/api/failure";
import { withAirportCodes, type Route } from "@/lib/advisor/airports";
import { transferAnswer, unverified, walletCheck, type Cabin, type HotelId } from "@/lib/advisor/answers";
import { BANK_POINTS } from "@/lib/advisor/names";
import { useSession } from "@/lib/auth/use-session";

export const HOME_CURRENCY = "INR";
const FRESH = { staleTime: 5 * 60_000, retry: false } as const;

/** The cards a check is about, and the points on them, as they were when it was asked. */
export type Held = { cards: string[]; points: Record<string, number> };

export type AdvisorWallet = {
  state: "loading" | "error" | "ready";
  retry: () => void;
  signedIn: boolean;
  /** True when the cards come from the account, false when they were picked on this page. */
  saved: boolean;
  held: Held;
  toggle: (cardId: string) => void;
  setPoints: (id: string, points: number) => void;
};

/** Saved cards for someone who has them; otherwise cards picked here, which stay on this page. */
export function useAdvisorWallet(): AdvisorWallet {
  const session = useSession();
  const signedIn = session.status === "signed-in";
  const projection = useQuery({
    queryKey: ["wallet-projection"],
    enabled: signedIn,
    queryFn: async () => unwrap(await getWalletProjectionAccountWalletProjectionGet({ client: apiClient })),
  });
  const [picked, setPicked] = useState<string[]>([]);
  const [typed, setTyped] = useState<Record<string, number>>({});

  const balances = projection.data?.points_balances ?? {};
  const own = [...(projection.data?.card_ids ?? []), ...Object.keys(balances).filter((id) => BANK_POINTS.has(id))];
  const saved = signedIn && own.length > 0;
  const cards = saved ? own : picked;
  const points: Record<string, number> = {};
  for (const id of cards) {
    const value = typed[id] ?? (saved ? balances[id] : undefined);
    if (value) points[id] = value;
  }
  const failed = signedIn && projection.isError;
  return {
    state: session.status === "loading" || (signedIn && projection.isPending) ? "loading" : failed ? "error" : "ready",
    retry: () => void projection.refetch(),
    signedIn,
    saved,
    held: { cards, points },
    toggle: (id) => setPicked((now) => (now.includes(id) ? now.filter((card) => card !== id) : [...now, id])),
    setPoints: (id, value) => setTyped((now) => ({ ...now, [id]: value })),
  };
}

async function ask(question: string, held: Held) {
  return unwrap(await postAdvisorAskAdvisorAskPost({
    client: apiClient,
    // The plain reader, not a language model: every answer is worked out and worded without one.
    body: { question: withAirportCodes(question), wallet_cards: held.cards, points_balances: held.points, home_currency: HOME_CURRENCY, use_llm: false },
  }));
}

const unreadable = () => new ApiError({ code: "unreadable", message: "The answer could not be read.", status: null });

export function useAsk(asked: { question: string; held: Held } | null) {
  return useQuery({
    ...FRESH,
    queryKey: ["advisor", "ask", asked],
    enabled: asked !== null,
    queryFn: () => ask(asked?.question ?? "", asked?.held ?? { cards: [], points: {} }),
  });
}

/**
 * What each card's points are worth with each partner. This goes through `/ask`, because
 * `/wallet-audit` wants the caller to say what a card's point is worth, and only the server knows.
 */
export function useWalletCheck(cards: string[]) {
  return useQuery({
    ...FRESH,
    queryKey: ["advisor", "wallet-check", cards],
    enabled: cards.length > 0,
    queryFn: async () => {
      const response = await ask("Which transfer partners are best for my cards?", { cards, points: {} });
      const parsed = walletCheck.safeParse(response.computed_result);
      if (response.intent_kind !== "wallet_audit" || !parsed.success) throw unreadable();
      return { check: parsed.data, unverified: unverified(response.provenance_warnings) };
    },
  });
}

/** How many card points it takes to get this many hotel points. */
export function useHotelTransfer(hotel: string, points: number, held: Held) {
  return useQuery({
    ...FRESH,
    queryKey: ["advisor", "hotel-transfer", hotel, points, held],
    enabled: held.cards.length > 0 && points > 0,
    queryFn: async () => {
      const response = await ask(`How many points do I need to transfer for ${points.toLocaleString("en-US")} ${hotel} points?`, held);
      const parsed = transferAnswer.safeParse(response.computed_result);
      if (response.intent_kind !== "points_transfer" || !parsed.success) throw unreadable();
      return { answer: parsed.data, unverified: unverified(response.provenance_warnings) };
    },
  });
}

export type FlightSearch = Route & { cabin: Cabin; date: string; travelers: number; cashMinor: number | null; held: Held };

export function useFlightOptions(search: FlightSearch | null) {
  return useQuery({
    ...FRESH,
    queryKey: ["advisor", "flights", search],
    enabled: search !== null && Object.keys(search.held.points).length > 0,
    queryFn: async () => {
      if (!search) throw unreadable();
      return unwrap(await postAdvisorDealsAdvisorDealsPost({
        client: apiClient,
        body: {
          origin_or_region: search.origin, destination_or_region: search.destination, cabin: search.cabin, travel_date: search.date,
          travelers: search.travelers, cash_benchmark_minor: search.cashMinor, wallet_balances: search.held.points,
          home_currency: HOME_CURRENCY, include_buy_points: false, max_results: 5,
        },
      }));
    },
  });
}

export type HotelStay = { hotel: HotelId; nights: number; cashMinor: number; points: number; feeMinor: number; freeNight: boolean };

/** What-if values of one hotel point, not claims about what it is worth: ₹0.50, ₹1, ₹1.50 and ₹2. */
export const POINT_VALUES_MICRO = [500_000, 1_000_000, 1_500_000, 2_000_000] as const;

export type HotelCase = { valueMicro: number; better: "cash" | "points"; cash: HotelArbitrageOption; points: HotelArbitrageOption; unverified: boolean };

/** The same stay, judged by the server once for each value a visitor might put on a point. */
export function useHotelCases(stay: HotelStay | null) {
  return useQueries({
    queries: POINT_VALUES_MICRO.map((valueMicro) => ({
      ...FRESH,
      queryKey: ["advisor", "hotel", stay, valueMicro],
      enabled: stay !== null,
      queryFn: async (): Promise<HotelCase> => {
        if (!stay) throw unreadable();
        const { luxury_stay: result } = unwrap(await postHotelArbitrageAdvisorHotelArbitragePost({
          client: apiClient,
          body: {
            kind: "luxury_stay", program_id: stay.hotel, currency: HOME_CURRENCY,
            nightly_cash_rates_minor: Array<number>(stay.nights).fill(stay.cashMinor),
            nightly_points: Array<number>(stay.nights).fill(stay.points),
            resort_fee_per_night_minor: stay.feeMinor,
            hotel_point_value_micro_major: valueMicro, user_has_award_eligibility: stay.freeNight,
          },
        }));
        const cash = result?.options.find((option) => option.option_kind === "cash");
        const points = result?.options.find((option) => option.option_kind === "points");
        if (!result || !cash || !points) throw unreadable();
        return { valueMicro, better: result.best_option_kind === "points" ? "points" : "cash", cash, points, unverified: unverified(result.provenance_warnings) };
      },
    })),
    combine: (results) => ({
      isPending: results.some((result) => result.isPending),
      error: results.find((result) => result.error)?.error ?? null,
      cases: results.flatMap((result) => (result.data ? [result.data] : [])),
      retry: () => { for (const result of results) if (result.isError) void result.refetch(); },
    }),
  });
}
