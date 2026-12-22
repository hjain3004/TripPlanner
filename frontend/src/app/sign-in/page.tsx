import type { Metadata } from "next";
import { Suspense } from "react";
import { SignInForm } from "@/components/product/auth/sign-in-form";
import { SiteHeader } from "@/components/product/site-header";
import { Skeleton } from "@/components/ui/skeleton";

export const metadata: Metadata = {
  title: "Sign in · TripPlanner",
  description: "Sign in or create an account to keep your cards, points balances and trips.",
};

export default function SignInPage() {
  return (
    <>
      <SiteHeader />
      <div className="mx-auto w-full max-w-[480px] px-[18px] py-14">
        <Suspense fallback={<Skeleton className="h-96 w-full" />}>
          <SignInForm />
        </Suspense>
      </div>
    </>
  );
}
