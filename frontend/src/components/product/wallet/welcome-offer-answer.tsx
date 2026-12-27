import type { ReactNode } from "react";
import { count } from "@/components/product/advisor/advisor-parts";
import { MoneyText } from "@/components/product/money-text";
import { TrustChip } from "@/components/product/trust-chip";
import { programName } from "@/lib/advisor/names";
import type { WelcomeWindowReport } from "@/lib/api";
import { formatDay } from "@/lib/plan/dates";
import { hasWindow, timingWords, tripSpendIsKnown, webLink, welcomeHeadline, welcomeNotes } from "@/lib/wallet/welcome";

/** The server's answer in plain words. Every amount is a field it sent; nothing is added up here. */
export function WelcomeAnswer({ report }: { report: WelcomeWindowReport }) {
  const notes = welcomeNotes(report);
  return (
    <div data-testid="welcome-answer" className="space-y-5 rounded-lg bg-accent-2 p-5">
      <h4 className="text-[20px] font-semibold leading-[1.25] tracking-[-0.02em] text-text">{welcomeHeadline(report)}</h4>
      {report.offer ? <Figures report={report} offer={report.offer} /> : <WithoutTerms report={report} />}
      {notes.length > 0 ? (
        <ul className="space-y-2 text-[15px] leading-[1.55] text-text">{notes.map((note) => <li key={note}>{note}</li>)}</ul>
      ) : null}
      {report.offer ? <OfferTerms offer={report.offer} /> : null}
      {hasWindow(report) && report.lines.length > 0 ? <TripLines report={report} /> : null}
    </div>
  );
}

/** The usual answer today: no terms on file. It says what is known and what to do next. */
function WithoutTerms({ report }: { report: WelcomeWindowReport }) {
  const spend = report.trip_counted_spend_minor;
  return (
    <div className="space-y-3 text-[15px] leading-[1.6] text-text">
      <p>So we can’t say if a bonus is waiting for you, and we won’t guess.</p>
      {tripSpendIsKnown(report) && spend > 0 ? (
        <p>This trip puts <MoneyText minor={spend} currency={report.trip.currency} className="font-semibold" /> on this card, after discounts. That is our estimate, and it is the figure to compare with your bank’s terms.</p>
      ) : null}
      <p><strong className="font-semibold">To check it yourself:</strong> open the welcome email or the card’s terms on your bank’s website. Look for how much to spend, the last day, and what doesn’t count.</p>
      {report.qualifying_spend_to_date_minor !== null ? <p className="text-text-muted">We didn’t need the amount you typed, and we haven’t saved it.</p> : null}
    </div>
  );
}

/** "Atmos points", but never "Reward Points points". */
function pointsName(program: string | null): string {
  const name = program ? programName(program) : "";
  return /\b(points|miles)$/i.test(name) ? name : `${name} points`.trim();
}

type Offer = NonNullable<WelcomeWindowReport["offer"]>;

function Row({ name, children, note }: { name: string; children: ReactNode; note?: ReactNode }) {
  return (
    <div className="py-3">
      <dt className="text-[14px] text-text-muted">{name}</dt>
      <dd className="mt-0.5 text-[18px] font-semibold tracking-[-0.01em] text-text">{children}</dd>
      {note ? <dd className="mt-1 text-[14px] leading-[1.5] text-text-muted">{note}</dd> : null}
    </div>
  );
}

function Figures({ report, offer }: { report: WelcomeWindowReport; offer: Offer }) {
  const { currency } = offer;
  const open = report.status === "active" || report.status === "closing_soon";
  const days = report.days_remaining;
  const after = report.shortfall_after_conditional_trip_minor;
  return (
    <dl className="divide-y divide-border border-y border-border">
      <Row name="Spend the offer asks for"><MoneyText minor={offer.min_spend_minor} currency={currency} /></Row>
      {report.qualifying_spend_to_date_minor !== null ? (
        <Row name="You have already spent" note={<TrustChip variant="needs-verification" label="Your figure, not checked" />}>
          <MoneyText minor={report.qualifying_spend_to_date_minor} currency={currency} />
        </Row>
      ) : null}
      {open && report.shortfall_minor !== null ? (
        <Row name="Still to spend" note={days === null ? null : days === 0 ? "Today is the last day." : `${days === 1 ? "1 day" : `${days} days`} left, until ${formatDay(report.window_closes_on, true)}.`}>
          <MoneyText minor={report.shortfall_minor} currency={currency} />
        </Row>
      ) : null}
      {open && tripSpendIsKnown(report) ? (
        <Row name="This trip could add" note={`Only what you pay by ${formatDay(report.window_closes_on, true)}, and only if the bank counts it.`}>
          <MoneyText minor={report.conditional_trip_spend_minor} currency={currency} />
        </Row>
      ) : null}
      {open && after !== null ? (
        <Row name="Left after this trip" note={after === 0 ? "That would be enough, if the bank counts all of it." : null}><MoneyText minor={after} currency={currency} /></Row>
      ) : open && report.trip_alone_clears_minimum_if_conditions_hold === true ? (
        <Row name="This trip alone">Would be enough, if the bank counts all of it</Row>
      ) : null}
    </dl>
  );
}

function OfferTerms({ offer }: { offer: Offer }) {
  const { provenance } = offer;
  const link = webLink(provenance.source_url);
  return (
    <div className="space-y-2 text-[15px] leading-[1.55] text-text">
      <p>
        <span className="font-semibold">{offer.title}</span>
        {offer.bonus_points !== null ? <span className="block">{count(offer.bonus_points)} {pointsName(offer.bonus_currency_id)}</span> : null}
        {offer.bonus_flat_minor !== null ? <span className="block"><MoneyText minor={offer.bonus_flat_minor} currency={offer.currency} /></span> : null}
      </p>
      <p className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {provenance.verification_status === "verified" ? <TrustChip variant="verified" label={`Terms checked ${formatDay(provenance.last_verified, true)}`} />
          : provenance.verification_status === "synthetic_fixture" ? <TrustChip variant="warning" label="Sample, not a real offer" />
          : <TrustChip variant="needs-verification" label="Not verified" />}
        {link ? <a href={link} target="_blank" rel="noreferrer" className="font-semibold text-primary underline underline-offset-4">Read the terms</a> : null}
      </p>
      <p className="text-text-muted">Your bank decides who gets the bonus, and we can’t see which offer it gave you.</p>
      {offer.eligibility_exclusions.length > 0 ? (
        <div className="pt-2">
          <h5 className="font-semibold">Who can’t get it</h5>
          <ul className="mt-1 list-disc space-y-1 pl-5">{offer.eligibility_exclusions.map((item) => <li key={item}>{item}</li>)}</ul>
        </div>
      ) : null}
    </div>
  );
}

function TripLines({ report }: { report: WelcomeWindowReport }) {
  return (
    <div>
      <h5 className="text-[15px] font-semibold text-text">What this trip puts on the card</h5>
      <ul className="mt-1 divide-y divide-border">
        {report.lines.map((line) => (
          <li key={line.line_id} className="flex items-baseline justify-between gap-4 py-2.5 text-[15px]">
            <span className="min-w-0 text-text">{line.label}<span className="block text-[14px] text-text-muted">{timingWords(line.assessment)}</span></span>
            <MoneyText minor={line.counted_minor} currency={line.currency} className="shrink-0 font-semibold text-text" />
          </li>
        ))}
      </ul>
      <p className="mt-2 text-[14px] leading-[1.55] text-text-muted">Amounts are our estimates after discounts. We assume you pay for flights, hotels and online bookings when you book, and for the rest while you are there. Banks leave out some spending, such as fees and refunds.</p>
    </div>
  );
}
