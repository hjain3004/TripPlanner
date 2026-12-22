import type { ReactNode } from "react";
import { SiteHeader } from "@/components/product/site-header";
import { cn } from "@/lib/utils";

/** The shell every planning screen shares: site header above one centred column. */
export function PlanFrame({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className="min-h-screen bg-bg font-ui text-text">
      <SiteHeader />
      <div className={cn("mx-auto w-full px-[38px] py-10 max-[650px]:px-[18px] max-[650px]:py-7", wide ? "max-w-[1240px]" : "max-w-[760px]")}>
        {children}
      </div>
    </div>
  );
}
