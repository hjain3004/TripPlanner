"use client";

/**
 * The authenticated wallet surface (spec 17 §3-4, A3).
 *
 * Every number shown here comes from the server. This component performs no
 * reward arithmetic and keeps nothing in browser-side storage — the wallet lives
 * in the account, and the projection the optimizer will consume is derived
 * server-side and only rendered here.
 */

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CreditCardIcon, PencilIcon, Trash2Icon } from "lucide-react";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";

import { CardChip, CardFace } from "@/components/product/card-face";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { CometCard } from "@/components/ui/comet-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { Skeleton } from "@/components/ui/skeleton";
import { programName } from "@/lib/advisor/names";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import {
  type ApiFailure,
  balanceSummary,
  balancesFromInput,
  digitsOf,
  editedBalances,
  failureOf,
  isConflict,
  last4FromInput,
  nicknameOr,
  newClientEventId,
  pointsOnlyOn,
  shownAmount,
  statementDayFrom,
} from "@/components/product/wallet/wallet-policy";
import { WelcomeOffer } from "@/components/product/wallet/welcome-offer";
import {
  type CardProductOut,
  type WalletEntryOut,
  apiClient,
  createWalletEntryAccountWalletPost,
  csrfHeaders,
  deleteWalletEntryAccountWalletEntryIdDelete,
  getCardProductsAccountCardProductsGet,
  getWalletAccountWalletGet,
  getWalletProjectionAccountWalletProjectionGet,
  meAuthMeGet,
  patchWalletEntryAccountWalletEntryIdPatch,
} from "@/lib/api";

export function WalletPanel() {
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<ApiFailure | null>(null);
  // Counts saved cards, so the form starts empty again after each one.
  const [added, setAdded] = useState(0);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [confirmingId, setConfirmingId] = useState<string | null>(null);

  const me = useQuery({
    queryKey: ["auth-me"],
    retry: false,
    queryFn: async () => {
      const { data, error } = await meAuthMeGet({ client: apiClient });
      if (error) throw error;
      return data ?? null;
    },
  });
  const signedIn = me.isSuccess && me.data !== null;

  const wallet = useQuery({
    queryKey: ["wallet"],
    enabled: signedIn,
    queryFn: async () => {
      const { data, error } = await getWalletAccountWalletGet({ client: apiClient });
      if (error) throw error;
      return (data ?? []) as WalletEntryOut[];
    },
  });

  const projection = useQuery({
    queryKey: ["wallet-projection"],
    enabled: signedIn,
    queryFn: async () => {
      const { data, error } = await getWalletProjectionAccountWalletProjectionGet({
        client: apiClient,
      });
      if (error) throw error;
      return data ?? { card_ids: [], points_balances: {} };
    },
  });

  const products = useQuery({
    queryKey: ["card-products"],
    enabled: signedIn,
    queryFn: async () => {
      const { data, error } = await getCardProductsAccountCardProductsGet({
        client: apiClient,
      });
      if (error) throw error;
      return (data ?? []) as CardProductOut[];
    },
  });

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ["wallet"] });
    void queryClient.invalidateQueries({ queryKey: ["wallet-projection"] });
  }

  const addCard = useMutation({
    mutationFn: async (body: {
      card_id: string;
      nickname: string;
      last4: string | null;
      points_balances: Record<string, number>;
      client_event_id: string;
    }) => {
      const { data, error } = await createWalletEntryAccountWalletPost({
        client: apiClient,
        headers: csrfHeaders(),
        body,
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setFailure(null);
      setAdded((count) => count + 1);
      refresh();
    },
    onError: (error) => setFailure(failureOf(error)),
  });

  const editCard = useMutation({
    mutationFn: async (vars: {
      entryId: string;
      expectedVersion: number;
      nickname: string;
      statementDay: number | null;
      points_balances: Record<string, number>;
      clientEventId: string;
    }) => {
      const { data, error } = await patchWalletEntryAccountWalletEntryIdPatch({
        client: apiClient,
        headers: csrfHeaders(),
        path: { entry_id: vars.entryId },
        body: {
          expected_version: vars.expectedVersion,
          nickname: vars.nickname,
          statement_day: vars.statementDay,
          points_balances: vars.points_balances,
          client_event_id: vars.clientEventId,
        },
      });
      if (error) throw error;
      return data;
    },
    onSuccess: () => {
      setFailure(null);
      setEditingId(null);
      refresh();
    },
    onError: (error) => setFailure(failureOf(error)),
  });

  const removeCard = useMutation({
    mutationFn: async (vars: { entryId: string; clientEventId: string }) => {
      const { error } = await deleteWalletEntryAccountWalletEntryIdDelete({
        client: apiClient,
        headers: csrfHeaders(),
        path: { entry_id: vars.entryId },
        query: { client_event_id: vars.clientEventId },
      });
      if (error) throw error;
    },
    onSuccess: () => {
      setFailure(null);
      setConfirmingId(null);
      refresh();
    },
    onError: (error) => setFailure(failureOf(error)),
  });

  // --- signed out ---------------------------------------------------------- #
  if (me.isLoading) {
    return (
      <div data-testid="wallet-loading" role="status" aria-label="Loading your wallet" className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
        <Skeleton className="aspect-[1.586] w-full" />
        <Skeleton className="aspect-[1.586] w-full" />
      </div>
    );
  }

  if (!signedIn) {
    return (
      <section data-testid="wallet-signed-out" className="max-w-[640px]">
        <h2 className="text-h2 font-semibold tracking-[-0.02em] text-text">Sign in to see your wallet</h2>
        <p className="mt-2 text-[17px] leading-[1.6] text-text-muted">Your cards and points balances are saved to your account.</p>
        <div className="mt-6 flex flex-wrap gap-4">
          <Button asChild size="lg"><Link href="/sign-in?next=/wallet">Sign in to continue</Link></Button>
          <Button asChild size="lg" variant="outline"><Link href="/sign-in?next=/wallet&mode=register">Create an account</Link></Button>
        </div>
      </section>
    );
  }

  const entries = wallet.data ?? [];
  const conflict = isConflict(failure);
  const nameOf = (cardId: string) => {
    const product = products.data?.find((item) => item.card_id === cardId);
    return product ? productName(product) : cardId;
  };

  return (
    <div className="grid gap-x-16 gap-y-14 lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="flex min-w-0 flex-col gap-14">
        {failure !== null && (
          <Alert
            data-testid={conflict ? "wallet-conflict" : "wallet-error"}
            variant="destructive"
          >
            <AlertTitle>
              {conflict ? "This wallet changed elsewhere" : "That didn't work"}
            </AlertTitle>
            <AlertDescription>
              {failure.message}
              {conflict && (
                <>
                  {" "}
                  <Button
                    data-testid="wallet-reload"
                    variant="link"
                    onClick={() => {
                      setFailure(null);
                      refresh();
                    }}
                  >
                    Reload the current version
                  </Button>
                </>
              )}
            </AlertDescription>
          </Alert>
        )}

        {wallet.isError && (
          <Alert data-testid="wallet-load-error" variant="destructive">
            <AlertTitle>Your wallet could not be loaded</AlertTitle>
            <AlertDescription>
              <Button data-testid="wallet-retry" variant="outline" className="mt-3" onClick={() => void wallet.refetch()}>
                Retry
              </Button>
            </AlertDescription>
          </Alert>
        )}

        {/* --- stored cards --- */}
        <section aria-labelledby="wallet-cards-heading">
          <h2 id="wallet-cards-heading" className="text-h2 font-semibold tracking-[-0.02em] text-text">
            Your cards
          </h2>

          {wallet.isLoading ? (
            <Skeleton data-testid="wallet-list-loading" className="mt-5 h-52 w-full" />
          ) : entries.length === 0 ? (
            <div className="mt-5 grid items-center gap-x-8 gap-y-5 sm:grid-cols-[minmax(0,240px)_1fr]">
              <div aria-hidden="true" className="grid aspect-[1.586] w-full place-items-center rounded-[16px] border-2 border-dashed border-border bg-surface">
                <CreditCardIcon className="size-8 text-text-muted" />
              </div>
              <p data-testid="wallet-empty" className="max-w-[44ch] text-[17px] leading-[1.6] text-text-muted">
                You have no cards saved yet. Add one and planning will use it.
              </p>
            </div>
          ) : (
            <ul data-testid="wallet-list" className="mt-5 grid gap-x-6 gap-y-9 sm:grid-cols-2">
              {entries.map((entry) => (
                <li key={entry.id} data-testid="wallet-entry" className="min-w-0">
                  <CometCard><CardFace cardId={entry.card_id}>
                    <div className="min-w-0">
                      <h3 className="truncate text-[20px] font-semibold leading-tight tracking-[-0.01em]">{entry.nickname}</h3>
                      <p className="mt-0.5 truncate text-[14px]">{nameOf(entry.card_id)}</p>
                    </div>
                    <div className="flex items-end justify-between gap-4">
                      <Balances balances={entry.points_balances} />
                      {entry.last4 !== null ? <p className="shrink-0 text-[14px] tabular-nums">ends {entry.last4}</p> : null}
                    </div>
                  </CardFace></CometCard>

                  <div className="-ml-3 mt-2 flex gap-1">
                    <Button
                      data-testid={`wallet-edit-${entry.id}`}
                      variant="ghost"
                      aria-label={`Edit ${entry.nickname}`}
                      onClick={() => {
                        setConfirmingId(null);
                        setEditingId(editingId === entry.id ? null : entry.id);
                      }}
                      aria-expanded={editingId === entry.id}
                    >
                      <PencilIcon aria-hidden="true" />Edit
                    </Button>
                    <Button
                      id={`wallet-remove-${entry.id}`}
                      data-testid={`wallet-remove-${entry.id}`}
                      variant="ghost"
                      aria-label={`Remove ${entry.nickname}`}
                      onClick={() => {
                        setEditingId(null);
                        setConfirmingId(entry.id);
                      }}
                    >
                      <Trash2Icon aria-hidden="true" />Remove
                    </Button>
                  </div>

                  {confirmingId === entry.id && (
                    <RemoveQuestion
                      nickname={entry.nickname}
                      lastPoints={pointsOnlyOn(entry, entries).map((currency) => `${(entry.points_balances[currency] ?? 0).toLocaleString("en-IN")} ${currency === entry.card_id ? `${nameOf(currency)} points` : programName(currency)}`)}
                      pending={removeCard.isPending}
                      onKeep={() => {
                        setConfirmingId(null);
                        document.getElementById(`wallet-remove-${entry.id}`)?.focus();
                      }}
                      onRemove={() => removeCard.mutate({ entryId: entry.id, clientEventId: newClientEventId() })}
                    />
                  )}

                  {editingId === entry.id && (
                    <EditCardForm
                      entry={entry}
                      cardLabel={nameOf(entry.card_id)}
                      pending={editCard.isPending}
                      onCancel={() => setEditingId(null)}
                      onSubmit={(nickname, balances, statementDay) =>
                        editCard.mutate({
                          entryId: entry.id,
                          expectedVersion: entry.version,
                          nickname,
                          statementDay,
                          points_balances: balances,
                          clientEventId: newClientEventId(),
                        })
                      }
                    />
                  )}

                  <WelcomeOffer entry={entry} />
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* --- what planning will use --- */}
        <section aria-labelledby="wallet-projection-heading">
          <h2 id="wallet-projection-heading" className="text-h2 font-semibold tracking-[-0.02em] text-text">
            What planning will use
          </h2>
          {projection.isLoading ? (
            <Skeleton className="mt-4 h-10 w-full" />
          ) : projection.isError ? (
            <Alert data-testid="wallet-projection-error" variant="destructive" className="mt-4">
              <AlertTitle>Planning wallet could not be loaded</AlertTitle>
              <AlertDescription>
                The saved wallet could not be confirmed. Retry before planning so the
                wallet summary is not mistaken for a cash-only result.
                <Button
                  data-testid="wallet-projection-retry"
                  variant="outline"
                  className="mt-3 w-fit"
                  onClick={() => void projection.refetch()}
                >
                  Retry
                </Button>
              </AlertDescription>
            </Alert>
          ) : (
            <div data-testid="wallet-projection" className="mt-3 text-[16px] leading-[1.6] text-text">
              {(projection.data?.card_ids.length ?? 0) === 0 ? (
                <p data-testid="wallet-projection-empty">
                  No cards saved, so planning will price this trip as cash only.
                </p>
              ) : (
                <>
                  <p data-testid="wallet-projection-cards">
                    Cards: {projection.data?.card_ids.map(nameOf).join(", ")}
                  </p>
                  <p data-testid="wallet-projection-points">
                    Points: {balanceSummary(projection.data?.points_balances ?? {}, programName)}
                  </p>
                </>
              )}
            </div>
          )}
        </section>
      </div>

      <div className="flex flex-col gap-6">
        <AddCardForm
          key={added}
          products={products.data ?? []}
          loading={products.isLoading}
          error={products.isError}
          onRetry={() => void products.refetch()}
          pending={addCard.isPending}
          onSubmit={(body) => addCard.mutate(body)}
        />
        <p data-testid="wallet-privacy-note" className="text-[14px] leading-[1.6] text-text-muted">
          Cardinerary stores the <strong className="font-semibold text-text">card product</strong> you hold and, if you
          choose, the last four digits so you can tell two cards apart. It never
          stores a full card number, expiry date, CVV, PIN, or any banking login.
        </p>
      </div>
    </div>
  );
}

function productName(product: CardProductOut): string {
  return `${product.issuer.replace(/ (Bank|Card)$/, "")} ${product.display_name}`;
}

/** Balances as the server stored them, one under the other. */
function Balances({ balances }: { balances: Record<string, number> }) {
  const currencies = Object.keys(balances).sort();
  if (currencies.length === 0) return <p className="text-[14px]">No balance recorded</p>;
  return (
    <ul className="min-w-0">
      {currencies.map((currency) => (
        <li key={currency} className="truncate text-[14px]">
          <span className="text-[20px] font-semibold tabular-nums">{(balances[currency] ?? 0).toLocaleString("en-IN")}</span>{" "}
          {programName(currency)}
        </li>
      ))}
    </ul>
  );
}

function AddCardForm({
  products,
  loading,
  error,
  onRetry,
  pending,
  onSubmit,
}: {
  products: CardProductOut[];
  loading: boolean;
  error: boolean;
  onRetry: () => void;
  pending: boolean;
  onSubmit: (body: {
    card_id: string;
    nickname: string;
    last4: string | null;
    points_balances: Record<string, number>;
    client_event_id: string;
  }) => void;
}) {
  const [cardId, setCardId] = useState("");
  const [nickname, setNickname] = useState("");
  const [last4, setLast4] = useState("");
  const [currency, setCurrency] = useState("");
  const [missingCard, setMissingCard] = useState(false);
  const [amount, setAmount] = useState("");

  const eligible = products.filter((p) => p.is_eligible);
  const chosen = eligible.find((product) => product.card_id === cardId);

  return (
    <section aria-labelledby="wallet-add-heading" className="rounded-lg border border-border bg-surface p-5 sm:p-6">
      <h2 id="wallet-add-heading" className="text-h3 font-semibold tracking-[-0.02em] text-text">
        Add a card
      </h2>

      {loading ? (
        <Skeleton className="mt-5 h-64 w-full" />
      ) : error ? (
        <Alert data-testid="wallet-products-error" variant="destructive" className="mt-5">
          <AlertTitle>Card products could not be loaded</AlertTitle>
          <AlertDescription>
            Approved card products are unavailable, so a card cannot be added safely.
            <Button data-testid="wallet-products-retry" variant="outline" className="mt-3 w-fit" onClick={onRetry}>
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : (
        <>
        <div className="mt-5">
          {chosen ? (
            <CometCard><CardFace cardId={chosen.card_id}>
              <div className="min-w-0">
                <p className="truncate text-[20px] font-semibold leading-tight tracking-[-0.01em]">{nicknameOr(nickname, "My card")}</p>
                <p className="mt-0.5 truncate text-[14px]">{productName(chosen)}</p>
              </div>
              <div className="flex items-end justify-between gap-4">
                <p className="text-[14px]">{amount ? <><span className="text-[20px] font-semibold tabular-nums">{shownAmount(amount)}</span> points</> : "No balance yet"}</p>
                {last4 ? <p className="shrink-0 text-[14px] tabular-nums">ends {last4}</p> : null}
              </div>
            </CardFace></CometCard>
          ) : (
            <div aria-hidden="true" className="grid aspect-[1.586] w-full place-items-center rounded-[16px] border-2 border-dashed border-text-faint bg-accent-2">
              <CreditCardIcon className="size-9 text-text-muted" strokeWidth={1.5} />
            </div>
          )}
        </div>
        <form
          data-testid="wallet-add-form"
          className="mt-5 flex flex-col gap-5"
          onSubmit={(event) => {
            event.preventDefault();
            if (!cardId) {
              setMissingCard(true);
              document.getElementById("wallet-card-product")?.focus();
              return;
            }
            onSubmit({
              card_id: cardId,
              nickname: nicknameOr(nickname, "My card"),
              last4: last4FromInput(last4),
              points_balances: balancesFromInput(currency, amount),
              client_event_id: newClientEventId(),
            });
          }}
        >
          <div className="flex flex-col gap-2">
            <Label id="wallet-card-product-label" htmlFor="wallet-card-product">Card</Label>
            <Picker
              id="wallet-card-product"
              aria-labelledby="wallet-card-product-label wallet-card-product"
              data-testid="wallet-card-product"
              aria-invalid={missingCard || undefined}
              aria-describedby={missingCard ? "wallet-card-missing" : undefined}
              placeholder="Choose a card"
              value={cardId}
              onChange={(chosen) => { setCardId(chosen); setCurrency(chosen); setMissingCard(false); }}
              options={eligible.map((product) => ({ value: product.card_id, label: productName(product), media: <CardChip cardId={product.card_id} /> }))}
            />
            {missingCard ? <p id="wallet-card-missing" role="alert" className="text-[14px] font-medium text-danger">Choose a card first</p> : null}
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="wallet-nickname">Nickname</Label>
            <Input
              id="wallet-nickname"
              data-testid="wallet-nickname"
              value={nickname}
              onChange={(event) => setNickname(event.target.value)}
              placeholder="Everyday card"
            />
          </div>

          <div className="flex flex-col gap-2">
            <Label htmlFor="wallet-last4">Last four digits (optional)</Label>
            <Input
              id="wallet-last4"
              data-testid="wallet-last4"
              inputMode="numeric"
              maxLength={4}
              value={last4}
              onChange={(event) => setLast4(digitsOf(event.target.value, 4))}
              aria-describedby="wallet-last4-help"
            />
            <span id="wallet-last4-help" className="text-[14px] text-text-muted">
              Four digits only, to tell two cards of the same product apart.
            </span>
          </div>

          <fieldset className="border-0 p-0">
            <legend className="mb-2 text-sm font-medium leading-none text-text">
              Points balance (optional)
            </legend>
            <PointsFields
              testId="wallet-points"
              cardId={cardId}
              cardLabel={chosen ? productName(chosen) : ""}
              currency={currency}
              amount={amount}
              onCurrency={setCurrency}
              onAmount={setAmount}
            />
          </fieldset>

          <Button data-testid="wallet-add-submit" type="submit" size="lg" disabled={pending}>
            {pending ? "Adding…" : "Add card"}
          </Button>
        </form>
        </>
      )}
    </section>
  );
}

/** Which points, from a list, and how many. A card's own points come first: those are the ones the Card advisor reads. */
function PointsFields({ testId, cardId, cardLabel, currency, amount, onCurrency, onAmount }: {
  testId: string;
  cardId: string;
  cardLabel: string;
  currency: string;
  amount: string;
  onCurrency: (currency: string) => void;
  onAmount: (amount: string) => void;
}) {
  const programs = usePlanOptions().data?.points_programs ?? [];
  const options = [
    ...(cardId ? [{ value: cardId, label: `${cardLabel} points`, media: <CardChip cardId={cardId} /> }] : []),
    ...programs.filter((program) => program.program_id !== cardId).map((program) => ({ value: program.program_id, label: program.display_name })),
  ];
  // A balance saved under a name we no longer list keeps its name.
  if (currency && !options.some((option) => option.value === currency)) options.push({ value: currency, label: programName(currency) });
  return (
    <div className="grid gap-3">
      <Picker aria-label="Points program" data-testid={`${testId}-currency`} placeholder="Choose your points" value={currency} onChange={onCurrency} options={options} />
      <Input
        aria-label="Points amount"
        data-testid={`${testId}-amount`}
        inputMode="numeric"
        className="h-14 text-[17px] font-semibold tabular-nums"
        value={shownAmount(amount)}
        onChange={(event) => onAmount(digitsOf(event.target.value, 9))}
        placeholder="How many points"
      />
    </div>
  );
}

/** Asks before a card goes. It takes the keyboard when it opens, and Escape keeps the card. */
function RemoveQuestion({ nickname, lastPoints, pending, onKeep, onRemove }: {
  nickname: string;
  /** Balances no other saved card holds. */
  lastPoints: string[];
  pending: boolean;
  onKeep: () => void;
  onRemove: () => void;
}) {
  const keepRef = useRef<HTMLButtonElement>(null);
  const textId = useId();
  useEffect(() => { keepRef.current?.focus(); }, []);
  return (
    <div
      data-testid="wallet-remove-confirm"
      role="alertdialog"
      aria-label={`Remove ${nickname}?`}
      aria-describedby={textId}
      className="mt-3 rounded-lg bg-accent-2 p-5"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || pending) return;
        event.stopPropagation();
        onKeep();
      }}
    >
      <div id={textId} className="space-y-2 text-[16px] text-text">
        <p>Remove {nickname}? Planning will stop using this card.</p>
        {lastPoints.length > 0 ? (
          <p data-testid="wallet-remove-points">
            It is the only card here with {new Intl.ListFormat("en-IN").format(lastPoints)}, so planning will stop counting them too.
            If you are also closing the card with your bank, use or move the points first: they are often lost with the last card.
          </p>
        ) : null}
      </div>
      <div className="mt-4 flex flex-wrap gap-3">
        <Button data-testid="wallet-remove-confirm-yes" variant="destructive" disabled={pending} onClick={onRemove}>
          {pending ? "Removing…" : "Remove card"}
        </Button>
        <Button ref={keepRef} data-testid="wallet-remove-confirm-no" variant="outline" onClick={onKeep}>Keep it</Button>
      </div>
    </div>
  );
}

function EditCardForm({
  entry,
  cardLabel,
  pending,
  onCancel,
  onSubmit,
}: {
  entry: WalletEntryOut;
  cardLabel: string;
  pending: boolean;
  onCancel: () => void;
  onSubmit: (nickname: string, balances: Record<string, number>, statementDay: number | null) => void;
}) {
  const firstCurrency = Object.keys(entry.points_balances)[0] ?? "";
  const [nickname, setNickname] = useState(entry.nickname);
  const [currency, setCurrency] = useState(firstCurrency || entry.card_id);
  const [amount, setAmount] = useState(
    firstCurrency === "" ? "" : String(entry.points_balances[firstCurrency] ?? ""),
  );
  const [statementDay, setStatementDay] = useState(entry.statement_day === null ? "" : String(entry.statement_day));
  const [wrongDay, setWrongDay] = useState(false);
  const dayId = `wallet-edit-statement-day-${entry.id}`;

  return (
    <form
      data-testid="wallet-edit-form"
      className="mt-3 flex flex-col gap-5 rounded-lg bg-accent-2 p-5"
      onSubmit={(event) => {
        event.preventDefault();
        const day = statementDayFrom(statementDay);
        if (day === undefined) {
          setWrongDay(true);
          document.getElementById(dayId)?.focus();
          return;
        }
        onSubmit(
          nicknameOr(nickname, entry.nickname),
          editedBalances(entry.points_balances, firstCurrency, currency, amount),
          day,
        );
      }}
    >
      <div className="flex flex-col gap-2">
        <Label htmlFor={`wallet-edit-nickname-${entry.id}`}>Nickname</Label>
        <Input
          id={`wallet-edit-nickname-${entry.id}`}
          data-testid="wallet-edit-nickname"
          value={nickname}
          onChange={(event) => setNickname(event.target.value)}
        />
      </div>
      <div className="flex flex-col gap-2">
        <Label htmlFor={dayId}>Statement day (optional)</Label>
        <Input
          id={dayId}
          data-testid="wallet-edit-statement-day"
          inputMode="numeric"
          value={statementDay}
          onChange={(event) => { setStatementDay(digitsOf(event.target.value, 2)); setWrongDay(false); }}
          aria-invalid={wrongDay || undefined}
          aria-describedby={`${dayId}-help`}
          placeholder="For example, 15"
        />
        <span id={`${dayId}-help`} role={wrongDay ? "alert" : undefined} className={wrongDay ? "text-[14px] font-medium text-danger" : "text-[14px] text-text-muted"}>
          {wrongDay ? "Choose a day from 1 to 31, or leave it empty." : "The day of the month your bill is made."}
        </span>
      </div>
      <PointsFields
        testId="wallet-edit"
        cardId={entry.card_id}
        cardLabel={cardLabel}
        currency={currency}
        amount={amount}
        onCurrency={setCurrency}
        onAmount={setAmount}
      />
      <div className="flex gap-3">
        <Button data-testid="wallet-edit-save" type="submit" disabled={pending}>
          {pending ? "Saving…" : "Save changes"}
        </Button>
        <Button data-testid="wallet-edit-cancel" type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  );
}
