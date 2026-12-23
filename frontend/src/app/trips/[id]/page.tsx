import type { Metadata } from "next";
import { Suspense } from "react";
import { TripScreen } from "@/components/product/trips/trip-detail";

export const metadata: Metadata = { title: "Saved trip · TripPlanner" };

export default async function TripPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const tripId = decodeURIComponent(id);
  return <Suspense><TripScreen key={tripId} tripId={tripId} /></Suspense>;
}
