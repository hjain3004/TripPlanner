import type { Metadata } from "next";
import { RequireSession } from "@/components/product/auth/require-session";
import { PlanFrame } from "@/components/product/plan/plan-frame";
import { TripList } from "@/components/product/trips/trip-list";

export const metadata: Metadata = {
  title: "Your trips · TripPlanner",
  description: "The trips you saved, with every version of each plan.",
};

export default function TripsPage() {
  return (
    <PlanFrame>
      <h1 className="font-display display-hero text-h1">Your trips</h1>
      <p className="mb-8 mt-2 max-w-[56ch] text-[16px] text-text">Plans you saved, newest first. Prices are the ones from the day each plan was saved.</p>
      <RequireSession next="/trips" reason="Saved trips belong to your account, so you can open them again on any device.">
        <TripList />
      </RequireSession>
    </PlanFrame>
  );
}
