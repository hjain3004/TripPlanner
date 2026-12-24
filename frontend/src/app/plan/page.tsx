import type { Metadata } from "next";
import { Suspense } from "react";
import { PlanArrival } from "@/components/product/plan/plan-arrival";
import { PlanScreen } from "@/components/product/plan/plan-screen";

export const metadata: Metadata = {
  title: "Plan a trip · TripPlanner",
  description: "A day-by-day plan, what it costs, and which of your cards to use.",
};

// Rendered on request. When Next.js 16.2 prepares this page ahead of time and it is opened with a query, such as
// `?quick=1`, the router drops every later move to another query, so a finished form never reached its plan.
export const dynamic = "force-dynamic";

export default function PlanPage() {
  return <Suspense><PlanArrival /><PlanScreen /></Suspense>;
}
