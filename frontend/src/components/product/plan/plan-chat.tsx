"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { MoneyText } from "@/components/product/money-text";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { FinalReport } from "@/lib/api";
import { failureFrom } from "@/lib/api/failure";
import { signInHref } from "@/lib/auth/safe-next";
import { chatExamples, chatProblem, readProposal, type ChatProblem, type ChatReply } from "@/lib/plan/plan-chat";
import { decideChange, openWorkspace, proposeChange, type PlanAsk } from "@/lib/plan/plan-chat-workspace";
import { placeName } from "@/lib/plan/places";
import { lookUpPlaces, useSuggestions } from "@/lib/plan/use-plan-options";
import { planState } from "@/lib/trips/plan-state";

const MOST_LETTERS = 500;
type Doing = "asking" | "applying" | "keeping" | null;

/** Ask for a change in words, see what it would do, then apply it or keep the plan. */
export function PlanChat({ sessionId, report, busy, onPlan, onReload }: {
  sessionId: string;
  report: FinalReport;
  /** The plan is being changed or saved some other way right now. */
  busy: boolean;
  onPlan: (report: FinalReport) => void;
  onReload: () => Promise<void>;
}) {
  const [words, setWords] = useState("");
  const [asked, setAsked] = useState("");
  /** `state` is the plan the reply is about; a reply to an earlier plan is out of date. */
  const [reply, setReply] = useState<{ about: ChatReply; state: string } | null>(null);
  const [problem, setProblem] = useState<(ChatProblem & { again?: () => void }) | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [doing, setDoing] = useState<Doing>(null);
  const working = useRef(false);
  const client = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const answer = useRef<HTMLDivElement>(null);
  const allowed = useSuggestions().data?.refinements_per_trip;
  const left = allowed === undefined ? null : Math.max(0, allowed - (report.freshness?.edit_count ?? 0));
  const used = left === 0;
  // One id per press, kept until the server has answered, so sending it again is the same request.
  const event = useRef<{ what: string; id: string } | null>(null);
  const eventId = (what: string) => {
    if (event.current?.what !== what) event.current = { what, id: crypto.randomUUID() };
    return event.current.id;
  };

  const run = async (kind: Exclude<Doing, null>, work: () => Promise<void>) => {
    if (working.current || busy) return;
    working.current = true;
    setDoing(kind);
    setProblem(null);
    setDone(null);
    try {
      await work();
    } catch (error) {
      const { status } = failureFrom(error);
      if (status !== null && status < 500) event.current = null;
      setProblem({ ...chatProblem(error, kind === "applying"), again: () => void run(kind, work) });
    } finally {
      working.current = false;
      setDoing(null);
      requestAnimationFrame(() => answer.current?.focus());
    }
  };

  const ask = (text: string, exact?: PlanAsk) => {
    const said = text.trim();
    if (!said) { input.current?.focus(); return; }
    setAsked(said);
    setReply(null);
    void run("asking", async () => {
      const what = exact ?? { text: said };
      const proposal = await proposeChange(sessionId, report, what, eventId(`ask:${JSON.stringify(what)}`));
      event.current = null;
      // A new destination comes as a code; the reply names it.
      const goal = (proposal.action.patch as { destination?: unknown } | undefined)?.destination;
      const places = typeof goal === "string" ? await lookUpPlaces(client, [goal, report.trip_spec?.destination_city ?? goal]).catch(() => []) : [];
      setReply({ about: readProposal(report, said, proposal, (code) => placeName(places, code)), state: planState(report) });
      setWords("");
    });
  };
  const decide = (proposalId: string, approve: boolean, applied: string) => run(approve ? "applying" : "keeping", async () => {
    await decideChange(sessionId, proposalId, approve, eventId(`${approve ? "apply" : "keep"}:${proposalId}`));
    if (approve) onPlan((await openWorkspace(sessionId)).report);
    event.current = null;
    setReply(null);
    setDone(approve ? applied : "Nothing was changed. Your plan is as it was.");
  });

  const outdated = reply !== null && reply.state !== planState(report);
  const about = outdated ? null : reply?.about ?? null;
  const examples = (
    <ul className="mt-3 flex flex-wrap gap-2">
      {chatExamples(report).map((example) => (
        <li key={example}><Button variant="outline" className="h-auto min-h-11 whitespace-normal py-2 text-left" disabled={busy || doing !== null} onClick={() => ask(example)}>“{example}”</Button></li>
      ))}
    </ul>
  );

  return (
    <section aria-labelledby="plan-chat-title" data-testid="plan-chat" className="rounded-xl border border-border bg-surface p-6 sm:p-8">
      <h2 id="plan-chat-title" className="font-ui text-[22px] font-semibold tracking-[-0.02em] text-text">Change this plan</h2>
      <form className="mt-4" onSubmit={(submit) => { submit.preventDefault(); ask(words); }}>
        <label htmlFor="plan-chat-words" className="mb-1.5 block text-[15px] font-semibold text-text">What should change?</label>
        <div className="flex flex-wrap gap-3">
          <Input ref={input} id="plan-chat-words" className="min-w-72 flex-1" value={words} maxLength={MOST_LETTERS} autoComplete="off" readOnly={doing !== null} aria-describedby="plan-chat-help" onChange={(change) => setWords(change.target.value)} />
          <Button type="submit" size="lg" disabled={busy || used || doing !== null}>{doing === "asking" ? "Checking…" : "See the change"}</Button>
        </div>
        <p id="plan-chat-help" className="mt-1.5 text-[14px] text-text-muted">
          {used
            ? "This trip has used all its changes. Make a new plan to change it again."
            : <>Ask for one change at a time. You see what it does first, and nothing changes until you press Apply.{left !== null ? ` You can change this trip ${left} more ${left === 1 ? "time" : "times"}.` : ""}</>}
        </p>
      </form>
      {!about && !problem && !outdated && doing === null ? examples : null}

      <div ref={answer} tabIndex={-1} aria-live="polite" className="outline-none">
        {doing === "asking" ? <p role="status" className="mt-5 text-[16px] text-text-muted">Working out what “{asked}” would change…</p> : null}
        {done ? <p className="mt-5 text-[16px] font-semibold text-text">{done}</p> : null}
        {outdated ? <p className="mt-5 text-[16px] text-text">Your plan has changed since you asked for “{asked}”. Ask again to see what it would do now.</p> : null}
        {about ? (
          <div className="mt-6 border-t border-border pt-5 text-[16px] text-text">
            <p className="text-[14px] text-text-muted">You asked: “{asked}”</p>
            {about.kind === "change" ? (
              <>
                <h3 className="mt-2 text-[18px] font-semibold">{about.title}</h3>
                <ul className="mt-2 max-w-[70ch] list-disc space-y-1 pl-5">{about.details.map((detail) => <li key={detail}>{detail}</li>)}</ul>
                <div className="mt-5 flex flex-wrap gap-3">
                  <Button disabled={busy || doing !== null} onClick={() => void decide(about.proposalId, true, about.apply === "Apply" ? "Done. Your plan is up to date." : "Done. We will use this for your future trips.")}>{doing === "applying" ? "Applying…" : about.apply}</Button>
                  <Button variant="outline" disabled={busy || doing !== null} onClick={() => void decide(about.proposalId, false, "")}>Keep my plan</Button>
                </div>
              </>
            ) : null}
            {about.kind === "question" ? (
              <>
                <p className="mt-2 font-semibold">{about.question}</p>
                <ul className="mt-3 flex flex-wrap gap-2">
                  {about.choices.map(({ id, label, ask: exact }) => (
                    <li key={id}>{exact ? <Button variant="outline" className="h-auto min-h-11 whitespace-normal py-2 text-left" disabled={busy || doing !== null} onClick={() => ask(label, exact)}>{label}</Button> : <span className="inline-flex min-h-11 items-center rounded-md bg-accent-2 px-4 text-[15px]">{label}</span>}</li>
                  ))}
                </ul>
                {about.choices.every((choice) => !choice.ask) ? <p className="mt-3 text-text-muted">Type your request again with that detail in it.</p> : null}
              </>
            ) : null}
            {about.kind === "answer" ? <p className="mt-2">{about.text}{about.price ? <> <MoneyText minor={about.price.minor} currency={about.price.currency} className="font-semibold" />.</> : null}</p> : null}
            {about.kind === "nothing" ? <p className="mt-2">{about.text}</p> : null}
          </div>
        ) : null}
        {problem ? (
          <div role="alert" className="mt-5 rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px] text-text">
            <p>{problem.message}</p>
            {problem.way === "examples" ? examples : null}
            {problem.way === "sign-in" ? <Link href={signInHref(`/plan?session=${sessionId}`)} className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">Sign in</Link> : null}
            {problem.way === "reload" ? <Button variant="outline" className="mt-3" onClick={() => { setReply(null); setProblem(null); void onReload(); }}>Load the latest plan</Button> : null}
            {problem.way === "again" ? <Button variant="outline" className="mt-3" onClick={problem.again}>Try again</Button> : null}
          </div>
        ) : null}
      </div>
    </section>
  );
}
