import type { Metadata } from "next";
import { Suspense } from "react";
import { PlanScreen } from "@/components/product/plan/plan-screen";

export const metadata: Metadata = {
  title: "Plan a trip · TripPlanner",
  description: "A day-by-day plan, what it costs, and which of your cards to use.",
};

export default function PlanPage() {
  return <Suspense><PlanScreen /></Suspense>;
}
