import type { CSSProperties, ReactNode } from "react";
import { CardChip, CardFace } from "@/components/product/card-face";
import { CoverImage } from "@/components/product/city-cover";
import { MoneyText } from "@/components/product/money-text";
import { TrustChip } from "@/components/product/trust-chip";
import type { SceneName } from "@/lib/scenes/scenes";
import { cn } from "@/lib/utils";
import styles from "@/themes/story.module.css";

const turn = (n: number) => ({ "--n": n }) as CSSProperties;

// Sizes are written out here: the class merger takes text-h1 for a colour and drops it beside text-text.

/** A sentence large enough to be the whole screen, read out word by word as it is scrolled. */
export function Said({ children }: { children: string }) {
  return (
    <p className={cn(styles.said, "mx-auto max-w-[19ch] py-[8svh] text-center font-display display-hero text-[34px] leading-[1.1] text-text sm:py-[14svh] sm:text-hero")}>
      {children.split(" ").map((word, index) => <span key={index}>{index > 0 ? " " : null}<span className={styles.word} style={turn(index)}>{word}</span></span>)}
    </p>
  );
}

/** What is in a plan, one full picture at a time. `before` and `after` are the sample trip's own figures. */
export function PlanStory({ before, after }: { before: number; after: number }) {
  return (
    <section aria-labelledby="inside-heading" className={cn(styles.story, "left-1/2 w-screen -translate-x-1/2")}>
      <div className={styles.stage}>
        <h2 id="inside-heading" className={cn(styles.title, "text-center font-display display-hero text-[40px] leading-[1.0] text-text sm:text-hero")}>What you get in a plan</h2>

        <Part at={0} next={27} view="marina" title="A plan for each day" text="Places in a sensible order, with travel times. Move, swap or remove anything.">
          <div className={cn(styles.piece, "w-full max-w-[460px] rounded-xl bg-surface p-5 text-text shadow-3 sm:p-8")}>
            <p className="flex items-center gap-3 text-[18px] font-semibold tracking-[-0.01em]">
              <span className="grid size-9 place-items-center rounded-full bg-accent-3 text-[16px] font-semibold tabular-nums">1</span>
              First day
            </p>
            <div className="relative mt-4 pl-12">
              <span aria-hidden="true" role="presentation" className={cn(styles.line, "absolute bottom-1 left-[17px] top-0 w-0.5 origin-top bg-accent-3")} />
            <ul className="space-y-4">
              <Place n={1} name="Gardens by the Bay" detail="Morning, nature">
                <span className="mt-2.5 flex items-center gap-3 text-[15px] font-medium"><CardChip cardId="sbi-cashback" />Use SBI Cashback here</span>
              </Place>
              <Place n={2} name="Merlion Park" detail="Afternoon, landmark" />
              <Place n={3} name="Singapore Botanic Gardens" detail="Evening, nature" />
            </ul>
            </div>
          </div>
        </Part>

        <Part at={27} next={52} view="dinner" title="A card for every payment" text="Which card to use where, and why that one." note="These three are from a sample plan.">
          <div className={cn(styles.hand, "mx-auto lg:mr-16")}>
            <Held cardId="sbi-cashback" name="SBI Cashback" use="Tickets" y="-52%" r="-5deg" />
            <Held cardId="axis-atlas" name="Axis Atlas" use="Flights" y="-26%" r="-1deg" />
            <Held cardId="hdfc-infinia" name="HDFC Infinia" use="Hotel" y="0%" r="3deg" />
          </div>
        </Part>

        <Part at={52} next={77} view="manhattan" title="The full cost" text="What the trip costs before and after your cards and points.">
          <div className={cn(styles.piece, "w-full max-w-[500px] space-y-7 rounded-xl bg-surface p-6 text-text shadow-3 sm:p-8")}>
            <Cost label="Before cards and points" minor={before} fill="bg-text-faint" to={1} />
            <Cost label="After cards and points" minor={after} fill="bg-accent-3" to={after / before} />
            <p className="text-[14px] text-text-muted">The sample trip further down this page.</p>
          </div>
        </Part>

        <Part at={77} view="bridge" title="Where each number came from" text="Every price shows its source and when it was last checked.">
          <ul className="flex w-full max-w-[460px] flex-col gap-3 text-text">
            <Fact n={0} what="Flight price"><TrustChip variant="needs-verification" label="Sample, not a live price" /></Fact>
            <Fact n={1} what="Reward rate"><TrustChip variant="needs-verification" label="Reward rate not checked by a person" /></Fact>
            <Fact n={2} what="Point value"><TrustChip variant="needs-verification" label="Point value not checked by a person" /></Fact>
          </ul>
        </Part>
      </div>
    </section>
  );
}

function Part({ at, next, view, title, text, note, children }: { at: number; next?: number; view: SceneName; title: string; text: string; note?: string; children: ReactNode }) {
  return (
    <div className={cn(styles.part, "on-deep bg-deep text-on-deep")} style={{ "--at": `${at}%`, "--next": next === undefined ? undefined : `${next}%` } as CSSProperties}>
      <div className={cn(styles.view, "absolute inset-0 -z-20")}><CoverImage view={view} /></div>
      <div aria-hidden="true" className="cover-shade absolute inset-0 -z-10" />
      <div className={cn(next !== undefined && styles.words, "mx-auto grid w-full max-w-[1240px] content-end items-end gap-x-16 gap-y-7 px-5 pb-8 pt-20 sm:px-8 sm:pb-14 lg:grid-cols-2 lg:content-center lg:items-center lg:pb-10")}>
        <div className={cn(styles.piece, "max-lg:order-2")}>
          <h3 className="max-w-[11ch] font-display display-hero text-[38px] leading-[1.02] max-lg:max-w-none sm:text-hero">{title}</h3>
          <p className="mt-3 max-w-[34ch] text-[17px] leading-[1.5] sm:mt-5 sm:text-[21px]">{text}</p>
          {note ? <p className="mt-2 text-[14px]">{note}</p> : null}
        </div>
        <div className="flex lg:justify-end">{children}</div>
      </div>
    </div>
  );
}

function Place({ n, name, detail, children }: { n: number; name: string; detail: string; children?: ReactNode }) {
  return (
    <li className={styles.piece} style={turn(n)}>
      <p className="text-[17px] font-semibold">{name}</p>
      <p className="text-[15px] text-text-muted">{detail}</p>
      {children}
    </li>
  );
}

function Held({ cardId, name, use, y, r }: { cardId: string; name: string; use: string; y: string; r: string }) {
  return (
    <div className={styles.card} style={{ "--y": y, "--r": r } as CSSProperties}>
      <CardFace cardId={cardId} className="shadow-3"><span className="flex items-baseline justify-between gap-3"><span className="text-[19px] font-semibold tracking-[-0.015em]">{name}</span><span className="text-[16px]">{use}</span></span></CardFace>
    </div>
  );
}

function Cost({ label, minor, fill, to }: { label: string; minor: number; fill: string; to: number }) {
  return (
    <div>
      <p className="text-[15px] text-text-muted">{label}</p>
      <MoneyText minor={minor} currency="INR" className="text-[32px] font-semibold leading-tight tracking-[-0.03em] text-text sm:text-[40px]" />
      <div aria-hidden="true" className="mt-2 h-4 overflow-hidden rounded-full bg-accent-1"><div className={cn(styles.bar, "h-full rounded-full", fill)} style={{ "--to": to } as CSSProperties} /></div>
    </div>
  );
}

function Fact({ n, what, children }: { n: number; what: string; children: ReactNode }) {
  return <li className={cn(styles.piece, "flex flex-wrap items-center justify-between gap-3 rounded-xl bg-surface px-5 py-4 text-[17px] font-semibold shadow-3")} style={turn(n)}>{what}{children}</li>;
}
