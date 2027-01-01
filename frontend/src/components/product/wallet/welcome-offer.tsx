"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useCallback, useId, useState } from "react";
import { LABEL, Notice, Working } from "@/components/product/advisor/advisor-parts";
import { Field } from "@/components/product/advisor/hotel-check";
import { WelcomeAnswer } from "@/components/product/wallet/welcome-offer-answer";
import { Button } from "@/components/ui/button";
import { Fold } from "@/components/ui/fold";
import { Picker } from "@/components/ui/picker";
import type { TripSummaryOut, WalletEntryOut } from "@/lib/api";
import { failureFrom } from "@/lib/api/failure";
import { signInHref } from "@/lib/auth/safe-next";
import { formatDay, today } from "@/lib/plan/dates";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { allPlaces, tripName } from "@/lib/trips/trip-text";
import { tripKeys, useTrips } from "@/lib/trips/use-trips";
import { spentToMinor, welcomeProblem } from "@/lib/wallet/welcome";
import { type WelcomeQuestion, useSaveOpenedOn, useWelcomeStatus } from "@/lib/wallet/welcome-queries";

/** Where one held card's welcome offer stands, against one saved trip. Trips are read once it is opened. */
export function WelcomeOffer({ entry }: { entry: WalletEntryOut }) {
  const [opened, setOpened] = useState(false);
  // "toggle" does not bubble, so it is caught on its way down.
  const watch = useCallback((node: HTMLDivElement) => {
    const open = () => setOpened(true);
    node.addEventListener("toggle", open, { capture: true, once: true });
    return () => node.removeEventListener("toggle", open, { capture: true });
  }, []);
  return (
    <div ref={watch}>
      <Fold className="mt-2" summary={<span>Welcome offer<span className="sr-only"> for {entry.nickname}</span></span>}>
        <div data-testid={`welcome-offer-${entry.id}`} className="space-y-6 pt-2">
          {opened ? <><OpenedOn entry={entry} /><PickTrip entry={entry} /></> : null}
        </div>
      </Fold>
    </div>
  );
}

function OpenedOn({ entry }: { entry: WalletEntryOut }) {
  const id = useId();
  const [changing, setChanging] = useState(false);
  const [day, setDay] = useState(entry.opened_on ?? "");
  const [error, setError] = useState<string>();
  const save = useSaveOpenedOn(entry);

  if (entry.opened_on && !changing) {
    return (
      <p className="flex flex-wrap items-center justify-between gap-x-3 text-[15px] text-text">
        Card opened {formatDay(entry.opened_on, true)}
        <Button variant="ghost" aria-label={`Change the day ${entry.nickname} was opened`} onClick={() => { setDay(entry.opened_on ?? ""); setChanging(true); }}>Change</Button>
      </p>
    );
  }
  return (
    <form
      noValidate
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        const found = day === "" ? "Pick the day you opened it" : day > today() ? "Pick today or an earlier day" : undefined;
        setError(found);
        if (found) return document.getElementById(id)?.focus();
        save.mutate(day, { onSuccess: () => setChanging(false) });
      }}
    >
      <Field id={id} type="date" label="When was this card opened?" max={today()} value={day} error={error} onChange={(event) => { setDay(event.target.value); setError(undefined); }} />
      <p className="text-[14px] leading-[1.5] text-text-muted">A welcome offer’s time usually starts on this day. We save it with your card.</p>
      {save.isError ? <Problem error={save.error} onRetry={() => save.reset()} onReload={() => save.reset()} /> : null}
      <div className="flex flex-wrap gap-3">
        <Button type="submit" variant="outline" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save date"}</Button>
        {changing ? <Button type="button" variant="ghost" onClick={() => { save.reset(); setError(undefined); setChanging(false); }}>Cancel</Button> : null}
      </div>
    </form>
  );
}

function PickTrip({ entry }: { entry: WalletEntryOut }) {
  const trips = useTrips();
  if (trips.isPending) return <Working label="Loading your saved trips" />;
  if (trips.isError) return <Problem error={trips.error} onRetry={() => void trips.refetch()} />;
  if (trips.data.length === 0) {
    return (
      <Notice>
        <p>Save a trip first. Then we can show what it puts on this card.</p>
        <Button asChild className="mt-4"><Link href="/plan">Plan a trip</Link></Button>
      </Notice>
    );
  }
  return <Ask entry={entry} trips={trips.data} />;
}

function Ask({ entry, trips }: { entry: WalletEntryOut; trips: TripSummaryOut[] }) {
  const id = useId();
  const places = allPlaces(usePlanOptions(trips.flatMap((trip) => [trip.origin_city, trip.destination_city])).data);
  const [chosen, setChosen] = useState(trips.length === 1 ? trips[0]?.id ?? "" : "");
  const [spent, setSpent] = useState("");
  const [errors, setErrors] = useState<{ trip?: string; spent?: string }>({});
  const [question, setQuestion] = useState<WelcomeQuestion | null>(null);
  // A trip deleted in another tab leaves the list; it is then no longer a choice.
  const trip = trips.find((item) => item.id === chosen);

  return (
    <div className="space-y-6">
      <form
        noValidate
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault();
          const spentMinor = spentToMinor(spent);
          const found = {
            trip: trip ? undefined : "Choose a trip",
            spent: spentMinor === undefined ? "Type an amount like 25,000, or leave it empty" : undefined,
          };
          setErrors(found);
          if (found.trip) return document.getElementById(`${id}-trip`)?.focus();
          if (spentMinor === undefined) return document.getElementById(`${id}-spent`)?.focus();
          if (trip) setQuestion({ tripId: trip.id, revision: trip.latest_revision, spentMinor });
        }}
      >
        <div>
          <label id={`${id}-trip-label`} htmlFor={`${id}-trip`} className={LABEL}>Saved trip</label>
          <Picker
            id={`${id}-trip`}
            aria-labelledby={`${id}-trip-label ${id}-trip`}
            placeholder="Choose a trip"
            value={trip?.id ?? ""}
            onChange={(next) => { setChosen(next); setQuestion(null); setErrors((now) => ({ ...now, trip: undefined })); }}
            aria-invalid={errors.trip ? true : undefined}
            aria-describedby={errors.trip ? `${id}-trip-error` : undefined}
            options={trips.map((item) => ({ value: item.id, label: tripName(item, places), note: `${formatDay(item.start_date)} to ${formatDay(item.end_date, true)}` }))}
          />
          {errors.trip ? <p id={`${id}-trip-error`} role="alert" className="mt-1.5 text-[14px] font-medium text-danger">{errors.trip}</p> : null}
        </div>
        <div>
          <Field
            id={`${id}-spent`}
            inputMode="decimal"
            label="Already spent on this card (optional)"
            placeholder="25,000"
            value={spent}
            error={errors.spent}
            onChange={(event) => { setSpent(event.target.value); setQuestion(null); setErrors((now) => ({ ...now, spent: undefined })); }}
          />
          <p className="mt-1.5 text-[14px] leading-[1.5] text-text-muted">Since you opened it, in the card’s own currency, without this trip. This is your figure: we don’t check it or save it.</p>
        </div>
        <Button type="submit">Check this card</Button>
      </form>
      <div aria-live="polite">
        {question ? <Result key={JSON.stringify(question)} entry={entry} question={question} onForget={() => setQuestion(null)} /> : null}
      </div>
    </div>
  );
}

function Result({ entry, question, onForget }: { entry: WalletEntryOut; question: WelcomeQuestion; onForget: () => void }) {
  const status = useWelcomeStatus(entry, question);
  if (status.isPending) return <Working label="Checking this card’s welcome offer" />;
  if (status.isError) return <Problem error={status.error} tripId={question.tripId} onRetry={() => void status.refetch()} onReload={onForget} />;
  return <WelcomeAnswer report={status.data} />;
}

function Problem({ error, tripId, onRetry, onReload }: { error: unknown; tripId?: string; onRetry: () => void; onReload?: () => void }) {
  const queryClient = useQueryClient();
  const { text, way } = welcomeProblem(failureFrom(error));
  const reload = (queryKey: readonly string[]) => { onReload?.(); void queryClient.invalidateQueries({ queryKey }); };
  return (
    <Notice alert>
      <p>{text}</p>
      {way === "sign-in" ? <Button asChild className="mt-4"><Link href={signInHref("/wallet")}>Sign in</Link></Button>
        : way === "open-trip" && tripId ? <Button asChild variant="outline" className="mt-4"><Link href={`/trips/${encodeURIComponent(tripId)}`}>Open this trip</Link></Button>
        : way === "reload-wallet" ? <Button variant="outline" className="mt-4" onClick={() => reload(["wallet"])}>Reload your cards</Button>
        : way === "reload-trips" ? <Button variant="outline" className="mt-4" onClick={() => reload(tripKeys.list)}>Reload your trips</Button>
        : <Button variant="outline" className="mt-4" onClick={onRetry}>Try again</Button>}
    </Notice>
  );
}
