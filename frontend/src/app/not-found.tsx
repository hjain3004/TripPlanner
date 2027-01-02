import type { Metadata } from "next";
import Link from "next/link";
import { AppFrame } from "@/components/product/app-frame";
import { PageCover } from "@/components/product/city-cover";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Page not found · Cardinerary" };

export default function NotFound() {
  return (
    <AppFrame cover={<PageCover plain="bridge" title={<>This page isn&rsquo;t here</>} intro="The address may be mistyped, or the page may have moved." />}>
      <div className="flex flex-wrap gap-3">
        <Button asChild size="lg"><Link href="/plan">Plan a trip</Link></Button>
        <Button asChild size="lg" variant="outline"><Link href="/trips">Open your trips</Link></Button>
      </div>
    </AppFrame>
  );
}
