import type { ReactNode } from "react";
import { SplitFrame } from "@/components/product/app-frame";
import { coverFor } from "@/components/product/city-cover";

/** The shell for a planning screen with one job. The view follows the trip once its city is known. */
export function PlanFrame({ children, place, aside }: { children: ReactNode; place?: string; aside?: ReactNode }) {
  return <SplitFrame view={coverFor(place)} aside={aside}>{children}</SplitFrame>;
}
