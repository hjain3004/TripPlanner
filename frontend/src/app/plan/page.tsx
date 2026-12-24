import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { PlanArrival } from "@/components/product/plan/plan-arrival";
import { PlanScreen } from "@/components/product/plan/plan-screen";

export const metadata: Metadata = {
  title: "Plan a trip · TripWise",
  description: "A day-by-day plan, what it costs, and which of your cards to use.",
};

/**
 * Rendered per request on purpose. Next keeps a prefetched copy of a static page and, when only the
 * `?…` part changes, leaves the old address on screen: a finished quick form never reached its plan.
 */
export default async function PlanPage() {
  await connection();
  return <Suspense><PlanArrival /><PlanScreen /></Suspense>;
}
