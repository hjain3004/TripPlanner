import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { SplitFrame } from "@/components/product/app-frame";
import { SignInForm } from "@/components/product/auth/sign-in-form";
import { coverFor } from "@/components/product/city-cover";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = {
  title: "Sign in · TripPlanner",
  description: "Sign in or create an account to keep your cards, points balances and trips.",
};

/** Per request, for the reason given in app/plan/page.tsx: `?mode=` switches between the two forms. */
export default async function SignInPage() {
  await connection();
  return (
    <SplitFrame view={coverFor(null, "bay")}>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <SignInForm />
      </Suspense>
    </SplitFrame>
  );
}
