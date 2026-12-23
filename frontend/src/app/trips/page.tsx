import type { Metadata } from "next";
import { AppFrame } from "@/components/product/app-frame";
import { RequireSession } from "@/components/product/auth/require-session";
import { PageCover } from "@/components/product/city-cover";
import { TripList } from "@/components/product/trips/trip-list";

export const metadata: Metadata = {
  title: "Your trips · TripPlanner",
  description: "The trips you saved, with every version of each plan.",
};

export default function TripsPage() {
  return (
    <AppFrame cover={<PageCover plain="harbour" title="Your trips" intro="Plans you saved, newest first. Prices are the ones from the day each plan was saved." />}>
      <RequireSession next="/trips" reason="Saved trips belong to your account, so you can open them again on any device.">
        <TripList />
      </RequireSession>
    </AppFrame>
  );
}
