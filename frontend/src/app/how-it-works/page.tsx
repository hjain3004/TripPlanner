import type { Metadata } from "next";
import { HomeOverview } from "@/components/product/home-overview";

export const metadata: Metadata = { title: "How it works | TripPlanner" };

export default function HowItWorksPage() {
  return <HomeOverview />;
}
