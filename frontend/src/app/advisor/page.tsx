import type { Metadata } from "next";
import { AdvisorScreen } from "@/components/product/advisor/advisor-screen";

export const metadata: Metadata = {
  title: "Card advisor · Cardinerary",
  description: "What your card points are worth, where they can take you, and when to pay cash.",
};

export default function AdvisorPage() {
  return <AdvisorScreen />;
}
