import type { Metadata } from "next";
import { TripScreen } from "@/components/product/trips/trip-detail";

export const metadata: Metadata = { title: "Saved trip · Cardinerary" };

export default async function TripPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const tripId = decodeURIComponent(id);
  // No Suspense around it: an empty fallback would be shown, as a blank page, between the list and the trip.
  return <TripScreen key={tripId} tripId={tripId} />;
}
