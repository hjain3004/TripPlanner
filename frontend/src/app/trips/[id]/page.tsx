import type { Metadata } from "next";
import { Suspense } from "react";
import { RequireSession } from "@/components/product/auth/require-session";
import { PlanFrame } from "@/components/product/plan/plan-frame";
import { TripDetail } from "@/components/product/trips/trip-detail";

export const metadata: Metadata = { title: "Saved trip · TripPlanner" };

export default async function TripPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const tripId = decodeURIComponent(id);
  return (
    <PlanFrame wide>
      <RequireSession next={`/trips/${encodeURIComponent(tripId)}`} reason="Saved trips can only be opened by the account that saved them.">
        <Suspense><TripDetail key={tripId} tripId={tripId} /></Suspense>
      </RequireSession>
    </PlanFrame>
  );
}
