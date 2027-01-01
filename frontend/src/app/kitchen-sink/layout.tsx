import type { ReactNode } from "react";
import { notFound } from "next/navigation";
import { MOCK_MODE } from "@/lib/api/client-config";

/** The component samples show invented figures, so only a test build has this page. */
export default function KitchenSinkLayout({ children }: { children: ReactNode }) {
  if (!MOCK_MODE) notFound();
  return children;
}
