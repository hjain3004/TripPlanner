"use client";

import Link from "next/link";
import { Check, CircleAlert, Pencil } from "lucide-react";
import { CardChip } from "@/components/product/card-face";
import { Button } from "@/components/ui/button";
import { balanceSummary } from "@/components/product/wallet/wallet-policy";
import { programName } from "@/lib/advisor/names";
import type { UserWallet } from "@/lib/api";
import { answerSourceLabel, type AnswerSource, type PendingProfileChange, type TripBriefPresentation } from "./conversational-types";

interface ReviewTripBriefProps {
  brief: TripBriefPresentation;
  /**
   * The wallet this session will plan with, as the server snapshotted it when
   * the session started. Passed down from `SessionOut.wallet` rather than
   * fetched here: the account's current wallet can differ if it was edited
   * mid-interview, and the traveler must see what confirmation will actually
   * use, not what the account happens to hold right now.
   */
  wallet: UserWallet;
  /** Card names by id, for the cards above. */
  cardNames?: Record<string, string>;
  isReady: boolean;
  readinessMessage?: string;
  onAmend: (sectionId: string) => void;
  onApproveProfileChange?: (changeId: string) => void;
  onConfirm: () => void;
  confirming?: boolean;
  actionsDisabled?: boolean;
  error?: string;
}

function SourceTag({ source, delegated }: { source: AnswerSource; delegated?: boolean }) {
  return <span className="rounded-full bg-accent-1 px-2.5 py-0.5 text-[13px] font-medium text-text">{answerSourceLabel(source, delegated)}</span>;
}

function ProfileChangeRow({ change, onApprove, disabled }: { change: PendingProfileChange; onApprove?: () => void; disabled?: boolean }) {
  return (
    <li className="flex flex-col gap-3 border-t border-border py-4 sm:flex-row sm:items-center sm:justify-between">
      <div>
        <p className="text-[16px] font-semibold text-text">{change.label}</p>
        <p className="mt-0.5 text-[15px] text-text-muted">{change.value}{change.reason ? `. ${change.reason}` : ""}</p>
      </div>
      {change.approved ? (
        <span className="inline-flex items-center gap-1.5 text-[14px] font-semibold text-success-text"><Check aria-hidden="true" className="size-4" /> Approved</span>
      ) : onApprove ? (
        <Button type="button" variant="outline" onClick={onApprove} disabled={disabled}>Save to profile</Button>
      ) : (
        <span className="text-[14px] text-text-muted">Review before saving</span>
      )}
    </li>
  );
}

/** The answers and the final go-ahead. The page it sits on owns the heading, `trip-brief-heading`. */
export function ReviewTripBrief({
  brief,
  wallet,
  cardNames = {},
  isReady,
  readinessMessage,
  onAmend,
  onApproveProfileChange,
  onConfirm,
  confirming = false,
  actionsDisabled = false,
  error,
}: ReviewTripBriefProps) {
  const unresolved = brief.unresolvedRequirements ?? [];
  const profileChanges = brief.pendingProfileChanges ?? [];

  return (
    <section aria-labelledby="trip-brief-heading" className="grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,1fr)_340px] lg:items-start">
      <div className="space-y-10">
        <div className="rounded-lg border border-border bg-surface">
          {brief.sections.map((section) => (
            <article key={section.id} className="border-t border-border px-5 py-6 first:border-t-0 sm:px-7">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <h2 className="text-h3 font-semibold tracking-[-0.02em] text-text">{section.title}</h2>
                  {section.description ? <p className="mt-1 text-[15px] text-text-muted">{section.description}</p> : null}
                </div>
                {section.amendable !== false ? (
                  <Button type="button" variant="ghost" className="-mr-3 -mt-2" onClick={() => onAmend(section.id)} aria-label={`Change ${section.title}`} disabled={actionsDisabled || confirming}>
                    <Pencil aria-hidden="true" /> Change
                  </Button>
                ) : null}
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-4 sm:gap-x-8">
                {section.items.map((item) => (
                  <div key={item.id} className="min-w-0">
                    <dt className="text-[14px] text-text-muted">{item.label}</dt>
                    <dd className="mt-0.5 text-[16px] text-text">
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-1"><span className="break-words font-medium">{item.value}</span>{item.source !== "trip" ? <SourceTag source={item.source} delegated={item.source === "delegated"} /> : null}</span>
                      {item.detail ? <p className="mt-1 text-[14px] text-text-muted">{item.detail}</p> : null}
                    </dd>
                  </div>
                ))}
              </dl>
            </article>
          ))}
        </div>

        {profileChanges.length > 0 ? (
          <article data-testid="pending-profile-changes">
            <h2 className="text-h3 font-semibold tracking-[-0.02em] text-text">Save these as profile defaults?</h2>
            <p className="mt-1 text-[16px] text-text-muted">Nothing changes in your saved profile until you approve it.</p>
            <ul className="mt-4 border-b border-border">{profileChanges.map((change) => <ProfileChangeRow key={change.id} change={change} onApprove={onApproveProfileChange ? () => onApproveProfileChange(change.id) : undefined} disabled={actionsDisabled || confirming} />)}</ul>
          </article>
        ) : null}

        {brief.assumptions && brief.assumptions.length > 0 ? (
          <article>
            <h2 className="text-h3 font-semibold tracking-[-0.02em] text-text">Assumptions</h2>
            <ul className="mt-3 max-w-[68ch] list-disc space-y-1.5 pl-5 text-[15px] leading-[1.6] text-text-muted marker:text-text-faint">{brief.assumptions.map((assumption) => <li key={assumption}>{assumption}</li>)}</ul>
          </article>
        ) : null}
      </div>

      <aside className="rounded-lg border border-border bg-surface p-6 shadow-2 lg:sticky lg:top-6" aria-label="Trip brief confirmation">
        <h2 className="flex items-center gap-2 text-h3 font-semibold tracking-[-0.02em] text-text">
          {isReady ? <Check aria-hidden="true" className="size-5 shrink-0 text-success-text" /> : <CircleAlert aria-hidden="true" className="size-5 shrink-0 text-warning-text" />}
          {isReady ? "Ready to plan" : "Not ready yet"}
        </h2>
        <p className="mt-2 text-[15px] leading-[1.6] text-text-muted">{readinessMessage ?? (isReady ? "This is the last review before planning starts." : "Complete the required answers before planning can start.")}</p>
        {unresolved.length > 0 ? <ul className="mt-4 list-disc space-y-1.5 border-t border-border pl-5 pt-4 text-[15px] text-text-muted">{unresolved.map((item) => <li key={item}>{item}</li>)}</ul> : null}
        <div className="mt-5 border-t border-border pt-5" data-testid="session-wallet-summary">
          <h3 className="text-[15px] font-semibold text-text">Paying with</h3>
          {wallet.card_ids.length === 0 ? (
            <p className="mt-1.5 text-[15px] leading-[1.6] text-text-muted" data-testid="session-wallet-empty">
              No cards saved, so this trip will be priced as cash only.{" "}
              <Link href="/wallet" className="font-semibold text-primary underline underline-offset-4">Add a card</Link>
            </p>
          ) : (
            <>
              <div className="mt-3 flex flex-wrap gap-1.5">{wallet.card_ids.map((id) => <CardChip key={id} cardId={id} />)}</div>
              <p className="mt-2 text-[15px] leading-[1.6] text-text" data-testid="session-wallet-cards">{wallet.card_ids.map((id) => cardNames[id] ?? "A saved card").join(", ")}</p>
              <p className="mt-1 text-[14px] text-text-muted" data-testid="session-wallet-points">{balanceSummary(wallet.points_balances ?? {}, programName)}</p>
              <Link href="/wallet" className="mt-1 inline-flex min-h-11 items-center text-[15px] font-semibold text-primary underline underline-offset-4">Manage your wallet</Link>
            </>
          )}
        </div>
        {error ? <p className="mt-4 text-[15px] text-danger" role="alert">{error}</p> : null}
        <Button type="button" size="lg" className="mt-5 w-full" disabled={!isReady || confirming || actionsDisabled} onClick={onConfirm}>
          {confirming ? "Confirming…" : "Build my trip"}
        </Button>
        <p className="mt-3 text-center text-[14px] text-text-muted">Nothing is booked</p>
      </aside>
    </section>
  );
}
