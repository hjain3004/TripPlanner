"use client";

import { useEffect, useRef, useState } from "react";
import { BedDoubleIcon, PlaneIcon, WalletCardsIcon, type LucideIcon } from "lucide-react";
import { Tabs as TabsPrimitive } from "radix-ui";
import { AdvisorProblem, Notice, Working } from "@/components/product/advisor/advisor-parts";
import { EMPTY_FLIGHT, FlightCheck, type FlightForm } from "@/components/product/advisor/flight-check";
import { FlightOptions } from "@/components/product/advisor/flight-options";
import { HotelCheck } from "@/components/product/advisor/hotel-check";
import { TransferOptions } from "@/components/product/advisor/transfer-options";
import { WalletValues } from "@/components/product/advisor/wallet-values";
import { YourCards } from "@/components/product/advisor/your-cards";
import { AppFrame } from "@/components/product/app-frame";
import { PageCover } from "@/components/product/city-cover";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { readAnswer, unverified, type HotelId } from "@/lib/advisor/answers";
import { useAdvisorWallet, useAsk, useWalletCheck, type AdvisorWallet, type Held } from "@/lib/advisor/use-advisor";
import type { AdvisorAskResponse, PlanOptionsOut } from "@/lib/api";
import { failureFrom } from "@/lib/api/failure";
import { formatDay } from "@/lib/plan/dates";
import { usePlanOptions } from "@/lib/plan/use-plan-options";

const EXAMPLES = [
  "Which transfer partners are best for my cards?",
  "How many Atlas points do I need for 30,000 Marriott points?",
  "Can I fly Delhi to London in business on points?",
] as const;

type Job = "cards" | "hotel" | "flight";
const JOBS: readonly { id: Job; icon: LucideIcon; title: string; text: string }[] = [
  { id: "cards", icon: WalletCardsIcon, title: "Check my cards", text: "What your points are worth, and where" },
  { id: "hotel", icon: BedDoubleIcon, title: "Cash or points for a hotel", text: "Which one costs you less" },
  { id: "flight", icon: PlaneIcon, title: "Fly on points", text: "Which cards can pay for a flight" },
];

/** All three stay mounted, so a half-filled form is still there after a look at another tab. */
const PANEL = "mt-10 outline-none data-[state=inactive]:hidden";

export function AdvisorScreen() {
  const wallet = useAdvisorWallet();
  const { data: options } = usePlanOptions();
  const [question, setQuestion] = useState("");
  const [asked, setAsked] = useState<{ question: string; turn: number } | null>(null);
  const [job, setJob] = useState<Job>("cards");
  const [hotel, setHotel] = useState<HotelId>("marriott-bonvoy");
  const [flight, setFlight] = useState<FlightForm>(EMPTY_FLIGHT);
  const jobsRef = useRef<HTMLHeadingElement>(null);

  const ask = (text: string) => {
    const wanted = text.trim();
    if (!wanted) return document.getElementById("advisor-question")?.focus();
    setQuestion(wanted);
    setAsked((last) => ({ question: wanted, turn: (last?.turn ?? 0) + 1 }));
  };
  const open = (next: Job) => { setJob(next); jobsRef.current?.focus(); jobsRef.current?.scrollIntoView({ block: "start" }); };

  const cover = (
    <PageCover plain="train" tall title="Card advisor" intro="Find out what your points are worth, where they can take you, and when cash is the better choice.">
      <form className="mt-8 max-w-[720px]" onSubmit={(event) => { event.preventDefault(); ask(question); }}>
        <label htmlFor="advisor-question" className="mb-2 block text-[16px] font-semibold">Ask about your cards</label>
        <div className="flex gap-3 max-sm:flex-col">
          <Input id="advisor-question" maxLength={300} autoComplete="off" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Can I fly Delhi to Singapore on points?" className="h-14 text-[17px] text-text sm:flex-1" />
          <Button type="submit" variant="cover" className="h-14 px-8 text-[17px]">Ask</Button>
        </div>
        <p id="advisor-examples" className="mt-5 text-[15px]">Or try one of these</p>
        <ul aria-labelledby="advisor-examples" className="mt-1.5 flex flex-wrap gap-x-7">
          {EXAMPLES.map((example) => (
            <li key={example}>
              <button type="button" onClick={() => ask(example)} className="min-h-11 cursor-pointer text-left text-[15px] font-semibold underline decoration-on-deep/50 underline-offset-4 transition-colors hover:decoration-on-deep">{example}</button>
            </li>
          ))}
        </ul>
      </form>
    </PageCover>
  );

  return (
    <AppFrame cover={cover} className="space-y-16 sm:space-y-20">
      {asked ? (
        <Answer
          key={asked.turn}
          question={asked.question}
          wallet={wallet}
          options={options}
          onHotel={(chain) => { setHotel(chain); open("hotel"); }}
          onFlight={(form) => { setFlight(form); open("flight"); }}
        />
      ) : null}
      <YourCards wallet={wallet} />
      <section aria-labelledby="advisor-jobs">
        <h2 id="advisor-jobs" ref={jobsRef} tabIndex={-1} className="scroll-mt-6 text-h2 font-semibold tracking-[-0.02em] text-text outline-none">What do you want to know?</h2>
        <TabsPrimitive.Root value={job} onValueChange={(next) => setJob(next as Job)} className="mt-6">
          <TabsPrimitive.List aria-label="What do you want to know?" className="grid gap-3 md:grid-cols-3">
            {JOBS.map(({ id, icon: Icon, title, text }) => (
              <TabsPrimitive.Trigger key={id} value={id} className="flex min-h-[76px] cursor-pointer items-center gap-4 rounded-lg border border-border bg-surface px-5 py-4 text-left transition-[background-color,border-color] hover:border-primary data-[state=active]:border-primary data-[state=active]:bg-accent-2 data-[state=active]:ring-1 data-[state=active]:ring-inset data-[state=active]:ring-primary">
                <Icon aria-hidden="true" className="size-7 shrink-0 text-primary" strokeWidth={1.75} />
                <span><span className="block text-[17px] font-semibold leading-snug tracking-[-0.01em] text-text">{title}</span><span className="block text-[15px] text-text-muted">{text}</span></span>
              </TabsPrimitive.Trigger>
            ))}
          </TabsPrimitive.List>
          <TabsPrimitive.Content value="cards" forceMount className={PANEL}><CardsCheck held={wallet.held} loading={wallet.state === "loading"} options={options} /></TabsPrimitive.Content>
          <TabsPrimitive.Content value="hotel" forceMount className={PANEL}><HotelCheck hotel={hotel} onHotel={setHotel} held={wallet.held} options={options} /></TabsPrimitive.Content>
          <TabsPrimitive.Content value="flight" forceMount className={PANEL}><FlightCheck form={flight} onForm={setFlight} held={wallet.held} options={options} /></TabsPrimitive.Content>
        </TabsPrimitive.Root>
      </section>
    </AppFrame>
  );
}

function CardsCheck({ held, loading, options }: { held: Held; loading: boolean; options?: PlanOptionsOut }) {
  const check = useWalletCheck(held.cards);
  if (loading) return <Working label="Loading your cards" />;
  if (held.cards.length === 0) return <Notice><a href="#your-cards" className="font-semibold text-primary underline underline-offset-4">Pick your cards</a> and we&rsquo;ll show what a point is worth with each airline and hotel partner.</Notice>;
  if (check.isPending) return <Working label="Checking your cards" />;
  if (check.isError) return <AdvisorProblem error={check.error} onRetry={() => void check.refetch()} />;
  return <WalletValues check={check.data.check} cards={held.cards} options={options} unverified={check.data.unverified} />;
}

type AnswerProps = { question: string; options?: PlanOptionsOut; onHotel: (hotel: HotelId) => void; onFlight: (form: FlightForm) => void };

/** A question asked before the wallet has loaded waits for it, so the answer is about the right cards. */
function Answer({ wallet, ...props }: AnswerProps & { wallet: AdvisorWallet }) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  useEffect(() => { headingRef.current?.focus(); }, []);
  return (
    <section data-testid="advisor-answer" aria-labelledby="advisor-answer-heading">
      <h2 id="advisor-answer-heading" ref={headingRef} tabIndex={-1} className="mb-6 max-w-[34ch] scroll-mt-6 text-h2 font-semibold leading-[1.15] tracking-[-0.02em] text-balance text-text outline-none">{props.question}</h2>
      <div aria-live="polite">
        {wallet.state === "loading" ? <Working label="Loading your cards" />
          : wallet.state === "error" ? <Notice>We need your cards to answer this, and your wallet did not load. Try again below.</Notice>
          : <AnswerBody {...props} held={wallet.held} />}
      </div>
    </section>
  );
}

function AnswerBody(props: AnswerProps & { held: Held }) {
  // The cards as they were when the question was asked; editing points must not ask again at every change.
  const [asked] = useState({ question: props.question, held: props.held });
  const answer = useAsk(asked);
  if (answer.isPending) return <Working label="Working out your answer" />;
  // A question the server refuses to read is unclear, not broken.
  if (answer.isError && !unreadableQuestion(answer.error)) return <AdvisorProblem error={answer.error} onRetry={() => void answer.refetch()} />;
  return <Reply {...props} askedCards={asked.held.cards} response={answer.data} />;
}

/** The answer itself, or an honest way on when the question needs more than words. */
function Reply({ question, askedCards, response, held, options, onHotel, onFlight }: AnswerProps & { held: Held; askedCards: string[]; response: AdvisorAskResponse | undefined }) {
  const reading = response ? readAnswer(question, response, askedCards.length > 0) : { kind: "unclear" as const };
  const flagged = unverified(response?.provenance_warnings);
  switch (reading.kind) {
    case "transfer":
      return <TransferOptions answer={reading.answer} options={options} unverified={flagged} />;
    case "wallet":
      return <WalletValues check={reading.check} cards={[...new Set([...askedCards, ...reading.check.evaluations.map((item) => item.card_id)])]} options={options} unverified={flagged} />;
    case "needs-cards":
      return <Notice>That depends on your cards. <a href="#your-cards" className="font-semibold text-primary underline underline-offset-4">Pick your cards</a>, then ask again.</Notice>;
    case "hotel":
      return (
        <Notice>
          <p>That depends on the hotel&rsquo;s price in money and in points. Type both, and we&rsquo;ll compare them.</p>
          <Button className="mt-4" onClick={() => onHotel(reading.hotel)}>Compare cash and points</Button>
        </Notice>
      );
    case "flight":
      return (
        <div className="space-y-5">
          <p className="max-w-[60ch] text-[16px] leading-[1.6] text-text-muted">This is an example for one traveler on {formatDay(reading.date, true)}. You can choose your own date below.</p>
          <FlightOptions search={{ ...reading.route, cabin: reading.cabin, date: reading.date, travelers: 1, cashMinor: null, held }} options={options} />
          <Button variant="outline" onClick={() => onFlight({ ...EMPTY_FLIGHT, ...reading.route, cabin: reading.cabin, date: reading.date })}>Change the date or add a cash price</Button>
        </div>
      );
    default:
      return (
        <Notice>
          <p className="font-semibold">We can&rsquo;t answer that one yet.</p>
          <p className="mt-1">You can ask what your points are worth, how many you need for a hotel, or how to fly between two cities. Name both cities, for example &ldquo;Delhi to London&rdquo;.</p>
        </Notice>
      );
  }
}

function unreadableQuestion(error: unknown): boolean {
  return failureFrom(error).status === 422;
}
