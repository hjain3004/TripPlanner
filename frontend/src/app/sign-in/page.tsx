import type { Metadata } from "next";
import { Suspense } from "react";
import { SplitFrame } from "@/components/product/app-frame";
import { SignInForm } from "@/components/product/auth/sign-in-form";
import { coverFor } from "@/lib/scenes/scenes";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = {
  title: "Sign in · Cardinerary",
  description: "Sign in or create an account to keep your cards, points balances and trips.",
};

export default function SignInPage() {
  return (
    <SplitFrame narrow view={coverFor(null, "tearoom")}>
      <Suspense fallback={<Skeleton className="h-96 w-full" />}>
        <SignInForm />
      </Suspense>
    </SplitFrame>
  );
}
