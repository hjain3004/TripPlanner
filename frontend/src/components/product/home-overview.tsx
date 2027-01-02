import Link from "next/link";
import { AppFrame } from "@/components/product/app-frame";
import { CoverImage, PageCover } from "@/components/product/city-cover";
import { coverFor } from "@/lib/scenes/scenes";
import { PlanStory, Said } from "@/components/product/plan-story";
import { Destinations } from "@/components/product/plan/destinations";
import { Button } from "@/components/ui/button";

/** No amounts here: a price is only ever shown in a plan, where it is real and has a source. */
const WAYS = [
  { title: "Transfer, then book", how: "Flights with bank points, the hotel on the card that earns the most." },
  { title: "Keep your points", how: "Pay cash today and hold on to every point." },
  { title: "Lowest cash today", how: "Use more points so less money leaves your account." },
] as const;

/** What the product does, on one page. It is `/how-it-works`; `/` and `/globe` lead here when their pictures are missing. */
export function HomeOverview() {
  return (
    <AppFrame cover={<Hero />} className="space-y-20 sm:space-y-28 sm:py-24">
      <Said>You say where. Cardinerary works out the days, the cost and the card to pay with.</Said>
      <PlanStory />
      <WaysToPay />
      <Destinations />
    </AppFrame>
  );
}

function Hero() {
  return (
    <PageCover tall place="NYC" title={<>One journey. Every advantage.</>} intro="Say where you want to go. Get a day-by-day plan, what it will cost, and which of your cards and points to pay with.">
      <div className="mt-8 flex flex-wrap items-center gap-x-7 gap-y-3">
        <Button asChild size="lg" variant="cover"><Link href="/plan">Plan a trip</Link></Button>
        <Link href="/wallet" className="inline-flex min-h-11 items-center text-[16px] font-semibold underline decoration-on-deep/50 underline-offset-4 transition-colors hover:decoration-on-deep">Add your cards</Link>
      </div>
    </PageCover>
  );
}

function WaysToPay() {
  return (
    <section aria-labelledby="ways-heading">
      <h2 id="ways-heading" className="max-w-[22ch] font-display display-hero text-h1 leading-[1.08] text-balance text-text">One trip can be paid for in three ways</h2>
      <p className="mt-4 max-w-[60ch] text-[18px] leading-[1.6] text-text-muted">Cardinerary compares them and says which one leaves you best off.</p>

      <div className="tip-up mt-10 grid overflow-hidden rounded-xl border border-border bg-surface shadow-3 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="on-deep relative isolate flex min-h-[220px] flex-col justify-end overflow-hidden bg-deep p-6 text-on-deep sm:p-8 lg:min-h-[460px]">
          <CoverImage view={coverFor("SIN")} sizes="(min-width: 1024px) 900px, 100vw" className="-z-20" />
          <span aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
          <p className="font-display display-hero text-[34px] leading-[1.02] sm:text-[46px]">Mumbai to Singapore</p>
        </div>
        <div className="flex flex-col">
          {WAYS.map((way) => (
            <article key={way.title} className="grid flex-1 content-center border-t border-border px-6 py-6 first:border-t-0 sm:px-8">
              <h3 className="text-[20px] font-semibold tracking-[-0.02em] text-text">{way.title}</h3>
              <p className="mt-1.5 max-w-[42ch] text-[15px] leading-[1.55] text-text-muted">{way.how}</p>
            </article>
          ))}
        </div>
      </div>
      <p className="mt-4 text-[14px] text-text-muted">Your plan shows the amounts for your own dates and cards. If we can’t find a real price, we say so.</p>
    </section>
  );
}
