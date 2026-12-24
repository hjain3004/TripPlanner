import Link from "next/link";
import { CalendarDaysIcon, CoinsIcon, SearchCheckIcon, WalletCardsIcon, type LucideIcon } from "lucide-react";
import { AppFrame } from "@/components/product/app-frame";
import { CardChip } from "@/components/product/card-face";
import { CoverImage, coverFor } from "@/components/product/city-cover";
import { MoneyText } from "@/components/product/money-text";
import { Destinations } from "@/components/product/plan/destinations";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Fixed sample figures, copied from the project's fixtures. They are shown as samples and never worked out here. */
const WAYS = [
  { title: "Transfer, then book", how: "Flights with bank points, the hotel on the card that earns the most.", cost: 9_640_000, unit: "effective trip cost", saving: 3_860_000 },
  { title: "Keep your points", how: "Pay cash today and hold on to every point.", cost: 13_500_000, unit: "cash total", note: "0 points used" },
  { title: "Lowest cash today", how: "Use more points so less money leaves your account.", cost: 2_180_000, unit: "and 112,000 points", note: "Cash-first option" },
] as const;

const PARTS: readonly { icon: LucideIcon; title: string; text: string }[] = [
  { icon: CalendarDaysIcon, title: "A plan for each day", text: "Places in a sensible order, with travel times. Move, swap or remove anything." },
  { icon: CoinsIcon, title: "The full cost", text: "What the trip costs before and after your cards and points." },
  { icon: WalletCardsIcon, title: "A card for every payment", text: "Which card to use where, and why that one." },
  { icon: SearchCheckIcon, title: "Where each number came from", text: "Every price shows its source and when it was last checked." },
];

/** What the product does, on one page. It is `/how-it-works`, and `/` too when the opening films are missing. */
export function HomeOverview() {
  return (
    <AppFrame cover={<Hero />} className="space-y-20 sm:space-y-28 sm:py-24">
      <WaysToPay />
      <InsideAPlan />
      <Destinations />
    </AppFrame>
  );
}

function Hero() {
  return (
    <section className="on-deep relative isolate overflow-hidden bg-deep text-on-deep">
      <CoverImage view={coverFor("NYC")} eager className="-z-20" />
      <div aria-hidden="true" className="cover-shade absolute inset-0 -z-10" />
      <div className="mx-auto flex min-h-[560px] w-full max-w-[1240px] flex-col justify-end px-5 pb-14 pt-24 sm:min-h-[calc(100dvh-68px)] sm:max-h-[860px] sm:px-8 sm:pb-20">
        <h1 className="font-display display-hero text-hero leading-[1.0]">
          One journey.
          <br />
          Every advantage.
        </h1>
        <p className="mt-6 max-w-[46ch] text-[18px] leading-[1.55] sm:text-[20px]">
          Say where you want to go. Get a day-by-day plan, what it will cost, and which of your cards and points to pay with.
        </p>
        <div className="mt-9 flex flex-wrap items-center gap-x-7 gap-y-3">
          <Button asChild size="lg" variant="cover"><Link href="/plan">Plan a trip</Link></Button>
          <Link href="/wallet" className="inline-flex min-h-11 items-center text-[16px] font-semibold underline decoration-on-deep/50 underline-offset-4 transition-colors hover:decoration-on-deep">Add your cards</Link>
        </div>
      </div>
    </section>
  );
}

function WaysToPay() {
  return (
    <section aria-labelledby="ways-heading">
      <h2 id="ways-heading" className="max-w-[22ch] font-display display-hero text-h1 leading-[1.08] text-balance text-text">One trip can be paid for in three ways</h2>
      <p className="mt-4 max-w-[60ch] text-[18px] leading-[1.6] text-text-muted">TripWise compares them and says which one leaves you best off.</p>

      <div className="mt-10 grid overflow-hidden rounded-xl border border-border bg-surface lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="on-deep relative isolate flex min-h-[220px] flex-col justify-end overflow-hidden bg-deep p-6 text-on-deep sm:p-8 lg:min-h-[460px]">
          <CoverImage view={coverFor("SIN")} sizes="(min-width: 1024px) 900px, 100vw" className="-z-20" />
          <span aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
          <p className="text-[28px] font-semibold leading-[1.1] tracking-[-0.028em] sm:text-[36px]">Mumbai to Singapore</p>
          <p className="mt-1.5 text-[16px] tabular-nums">12 to 18 October, 6 nights</p>
        </div>
        <div className="flex flex-col">
          {WAYS.map((way, index) => (
            <article key={way.title} className={cn("grid flex-1 content-center gap-x-6 gap-y-3 border-t border-border px-6 py-6 first:border-t-0 sm:grid-cols-[minmax(0,1fr)_auto] sm:px-8", index === 0 && "bg-accent-2")}>
              <div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                  <h3 className="text-[20px] font-semibold tracking-[-0.02em] text-text">{way.title}</h3>
                  {index === 0 ? <span className="rounded-full bg-accent-3 px-2.5 py-0.5 text-[13px] font-semibold text-text">Recommended</span> : null}
                </div>
                <p className="mt-1.5 max-w-[42ch] text-[15px] leading-[1.55] text-text-muted">{way.how}</p>
              </div>
              <div className="sm:text-right">
                <p className="text-[24px] font-semibold leading-none tracking-[-0.02em] text-text"><MoneyText minor={way.cost} /></p>
                <p className="mt-1.5 text-[14px] text-text-muted">{way.unit}</p>
                <p className={cn("mt-0.5 text-[14px]", "saving" in way ? "font-semibold text-savings-text" : "text-text-muted")}>{"saving" in way ? <>Save <MoneyText minor={way.saving} /></> : way.note}</p>
              </div>
            </article>
          ))}
        </div>
      </div>
      <p className="mt-4 text-[14px] text-text-muted">Sample prices, last checked 25 Jul 2026. Your plan uses your own dates and cards.</p>
    </section>
  );
}

function InsideAPlan() {
  return (
    <section aria-labelledby="inside-heading" className="grid items-center gap-x-20 gap-y-12 lg:grid-cols-2">
      <div>
        <h2 id="inside-heading" className="max-w-[16ch] font-display display-hero text-h1 leading-[1.08] text-balance text-text">What you get in a plan</h2>
        <ul className="mt-8 space-y-6">
          {PARTS.map(({ icon: Icon, title, text }) => (
            <li key={title} className="flex gap-4">
              <Icon aria-hidden="true" className="mt-0.5 size-6 shrink-0 text-primary" strokeWidth={1.75} />
              <div>
                <h3 className="text-[18px] font-semibold tracking-[-0.01em] text-text">{title}</h3>
                <p className="mt-1 max-w-[48ch] text-[16px] leading-[1.6] text-text-muted">{text}</p>
              </div>
            </li>
          ))}
        </ul>
      </div>
      <SampleDay />
    </section>
  );
}

/** A piece of a real plan page, in the same dress as the page itself. */
function SampleDay() {
  return (
    <div className="on-deep relative isolate overflow-hidden rounded-xl bg-deep p-5 sm:p-10">
      <CoverImage view={coverFor("LON")} sizes="(min-width: 1024px) 900px, 100vw" className="-z-20" />
      <div className="rounded-lg bg-surface p-5 text-text shadow-2 sm:p-7">
        <p className="flex items-center gap-3 text-[18px] font-semibold tracking-[-0.01em]">
          <span className="grid size-9 place-items-center rounded-full bg-accent-3 text-[16px] font-semibold tabular-nums">1</span>
          First day
        </p>
        <ul className="mt-5 divide-y divide-border">
          <SamplePlace name="Gardens by the Bay" detail="Morning, nature" cardId="hdfc-infinia" card="HDFC Infinia" />
          <SamplePlace name="Merlion Park" detail="Afternoon, landmark" />
          <SamplePlace name="Singapore Botanic Gardens" detail="Evening, nature" />
        </ul>
      </div>
    </div>
  );
}

function SamplePlace({ name, detail, cardId, card }: { name: string; detail: string; cardId?: string; card?: string }) {
  return (
    <li className="py-4 first:pt-0 last:pb-0">
      <p className="text-[17px] font-semibold">{name}</p>
      <p className="text-[15px] text-text-muted">{detail}</p>
      {cardId ? <p className="mt-3 flex items-center gap-3 text-[15px] font-medium"><CardChip cardId={cardId} />Use {card} here</p> : null}
    </li>
  );
}
