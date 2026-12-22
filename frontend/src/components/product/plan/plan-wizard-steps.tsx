"use client";

import { useState } from "react";
import { Alert } from "@/components/ui/alert";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { WizardData } from "@/lib/wizard/types";

export const STEPS = [
  { num: 1, label: "Trip basics" },
  { num: 2, label: "Wallet" },
  { num: 3, label: "Preferences" },
  { num: 4, label: "Review" },
  { num: 5, label: "Submit" },
];

export function StepTripBasics({ wizard, update }: { wizard: WizardData; update: (p: Partial<WizardData>) => void }) {
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3">
        <div>
          <Label htmlFor="origin">Origin</Label>
          <Input id="origin" placeholder="e.g. DEL" value={wizard.origin} onChange={(e) => update({ origin: e.target.value })} aria-label="Origin airport code" />
        </div>
        <div>
          <Label htmlFor="destination">Destination</Label>
          <Input id="destination" placeholder="e.g. SIN" value={wizard.destination} onChange={(e) => update({ destination: e.target.value })} aria-label="Destination airport code" />
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <Label htmlFor="start-date">Start date</Label>
          <Input id="start-date" type="date" value={wizard.startDate} onChange={(e) => update({ startDate: e.target.value })} aria-label="Trip start date" />
        </div>
        <div>
          <Label htmlFor="end-date">End date</Label>
          <Input id="end-date" type="date" value={wizard.endDate} onChange={(e) => update({ endDate: e.target.value })} aria-label="Trip end date" />
        </div>
      </div>
      <div>
        <Label htmlFor="travelers">Travelers</Label>
        <Input id="travelers" type="number" min={1} max={9} value={String(wizard.travelers)} onChange={(e) => update({ travelers: Math.max(1, parseInt(e.target.value) || 1) })} aria-label="Number of travelers" />
      </div>
    </div>
  );
}

export function StepWallet({ wizard, update }: { wizard: WizardData; update: (p: Partial<WizardData>) => void }) {
  const [cardInput, setCardInput] = useState(wizard.cardIds.join(", "));
  const [programInput, setProgramInput] = useState(
    Object.entries(wizard.pointsBalances).map(([k, v]) => `${k}:${v}`).join(", ")
  );
  return (
    <div className="space-y-4">
      <div>
        <Label htmlFor="card-ids">Your cards</Label>
        <Input id="card-ids" placeholder="e.g. hdfc-infinia, amex-platinum" value={cardInput}
          onChange={(e) => setCardInput(e.target.value)}
          onBlur={() => update({ cardIds: cardInput.split(",").map((s) => s.trim()).filter(Boolean) })}
          aria-label="Credit card IDs (comma-separated)" />
        <p className="text-xs text-text mt-1">Comma-separated card IDs. Leave empty to use demo wallet.</p>
      </div>
      <div>
        <Label htmlFor="points">Points balances</Label>
        <Input id="points" placeholder="e.g. voyager-prime:140000, star-alliance:50000" value={programInput}
          onChange={(e) => setProgramInput(e.target.value)}
          onBlur={() => {
            const balances: Record<string, number> = {};
            for (const pair of programInput.split(",").map((s) => s.trim()).filter(Boolean)) {
              const [k, v] = pair.split(":");
              if (k && v) balances[k.trim()] = parseInt(v.trim()) || 0;
            }
            update({ pointsBalances: balances });
          }}
          aria-label="Points balances (program:amount)" />
        <p className="text-xs text-text mt-1">Format: program:amount, comma-separated.</p>
      </div>
    </div>
  );
}

export function StepPreferences({ wizard, update }: { wizard: WizardData; update: (p: Partial<WizardData>) => void }) {
  const [interestInput, setInterestInput] = useState(wizard.interests.join(", "));
  return (
    <div className="space-y-4">
      <div>
        <Label htmlFor="budget-style">Budget style</Label>
        <Select value={wizard.budgetStyle} onValueChange={(v: "budget" | "balanced" | "luxury") => update({ budgetStyle: v })}>
          <SelectTrigger id="budget-style" aria-label="Budget style"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="budget">Budget</SelectItem>
            <SelectItem value="balanced">Balanced</SelectItem>
            <SelectItem value="luxury">Luxury</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div>
        <Label htmlFor="pace">Pace</Label>
        <Select value={wizard.pace} onValueChange={(v: "relaxed" | "moderate" | "packed") => update({ pace: v })}>
          <SelectTrigger id="pace" aria-label="Trip pace"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="relaxed">Relaxed</SelectItem>
            <SelectItem value="moderate">Moderate</SelectItem>
            <SelectItem value="packed">Packed</SelectItem>
          </SelectContent>
        </Select>
      </div>
      <div>
        <Label htmlFor="interests">Interests</Label>
        <Input id="interests" placeholder="e.g. nature, food, shopping" value={interestInput}
          onChange={(e) => setInterestInput(e.target.value)}
          onBlur={() => update({ interests: interestInput.split(",").map((s) => s.trim()).filter(Boolean) })}
          aria-label="Interests (comma-separated)" />
      </div>
    </div>
  );
}

export function StepReview({ wizard, update, composeRawRequest: compose, unresolvedList }: {
  wizard: WizardData; update: (p: Partial<WizardData>) => void;
  composeRawRequest: (d: WizardData) => string;
  unresolvedList: string[];
}) {
  const composed = wizard.editedRawRequest ?? compose(wizard);
  return (
    <div className="space-y-4">
      {unresolvedList.length > 0 && (
        <Alert>
          <p className="text-xs font-medium">The following details need attention:</p>
          <ul className="list-disc list-inside text-xs mt-1">
            {unresolvedList.map((q, i) => <li key={i}>{q}</li>)}
          </ul>
        </Alert>
      )}
      <div>
        <Label htmlFor="raw-preview">Request that will be sent</Label>
        <textarea
          id="raw-preview"
          /* token-lint-disable-next-line no-dead-classes -- arbitrary opacity values (ring-primary/30, bg-primary/30, etc.) compile to direct CSS values, not class names */
          className="h-24 w-full rounded-lg border border-border bg-transparent px-2.5 py-1.5 text-sm transition-colors outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-primary/30 placeholder:text-text-muted resize-none"
          value={wizard.editedRawRequest ?? composed}
          onChange={(e) => update({ editedRawRequest: e.target.value })}
          aria-label="Request preview — edit if needed"
        />
        <p className="text-xs text-text mt-1">Edit the text directly if the auto-composed request needs adjustment.</p>
      </div>
      <div className="text-sm space-y-1">
        <h2 className="font-medium text-sm">Wallet summary</h2>
        {wizard.cardIds.length > 0 ? (
          <p className="text-text">Cards: {wizard.cardIds.join(", ")}</p>
        ) : (
          <p className="text-text">No cards specified — demo wallet will be used.</p>
        )}
        {Object.keys(wizard.pointsBalances).length > 0 && (
          <p className="text-text">Points: {Object.entries(wizard.pointsBalances).map(([k, v]) => `${k}: ${v.toLocaleString()}`).join(", ")}</p>
        )}
      </div>
    </div>
  );
}

export function StepSubmit({ wizard, composeRawRequest: compose }: { wizard: WizardData; composeRawRequest: (d: WizardData) => string }) {
  const raw = wizard.editedRawRequest ?? compose(wizard);
  return (
    <div className="space-y-4 text-sm">
      <p>You are about to submit this trip plan request:</p>
      {/* token-lint-disable-next-line no-dead-classes -- arbitrary opacity values compile to direct CSS values, not class names */}
      <div className="rounded-lg border border-border bg-accent-2/30 p-3">
        <p className="font-mono text-xs">{raw}</p>
        {wizard.cardIds.length > 0 && (
          <p className="text-xs text-text-muted mt-2">Wallet: {wizard.cardIds.join(", ")}</p>
        )}
      </div>
    </div>
  );
}

export function stepHeading(step: number, unresolved: string[]): string {
  if (step === 1) return "Where are you going?";
  if (step === 2) return "Your cards and points";
  if (step === 3) return "Trip preferences";
  if (step === 4) return unresolved.length > 0 ? "Review & fix details" : "Review your trip";
  return "Ready to generate";
}
