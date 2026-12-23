"use client";

import { useState } from "react";
import { AccessibilityIcon, BedDoubleIcon, CoinsIcon, PlaneIcon, SlidersHorizontalIcon, SunriseIcon, UtensilsIcon, type LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect } from "@/components/ui/native-select";
import { formatDay } from "@/lib/plan/dates";
import { cn } from "@/lib/utils";
import {
  getPreferenceSourceLabel,
  getPreferenceStatusLabel,
} from "./profile-policy";
import { editablePreferenceValue } from "./profile-projection";
import { PreferenceConfirmationDialog } from "./preference-confirmation-dialog";
import type {
  PreferenceDraft,
  ProfilePreferenceField,
  ProfilePreferenceGroup,
  PreferenceValue,
} from "./types";

interface PreferenceGroupCardProps {
  group: ProfilePreferenceGroup;
  onSave: (groupId: string, values: PreferenceDraft) => boolean | Promise<boolean>;
  onReset: (groupId: string) => boolean | Promise<boolean>;
  onRemove: (groupId: string) => boolean | Promise<boolean>;
}

const ICONS: Record<string, LucideIcon> = {
  flight: PlaneIcon,
  stay: BedDoubleIcon,
  rhythm: SunriseIcon,
  experiences: UtensilsIcon,
  constraints: AccessibilityIcon,
  optimization: CoinsIcon,
};

const statusClasses: Record<ProfilePreferenceGroup["updateStatus"], string> = {
  saved: "bg-success/15 text-success-text",
  pending: "bg-warning/20 text-warning-text",
  "needs-review": "bg-accent-2 text-text",
  "not-set": "bg-bg text-text-muted",
};

function initialDraft(group: ProfilePreferenceGroup): PreferenceDraft {
  return Object.fromEntries(group.fields.map((field) => [field.id, editablePreferenceValue(field)]));
}

function displayValue(field: ProfilePreferenceField): string {
  if (field.value === "Not set") return "Not set";
  if (Array.isArray(field.value)) return field.value.join(", ");
  if (typeof field.value === "boolean") return field.value ? "Yes" : "No";
  if (typeof field.value === "number") return field.value.toLocaleString();
  return field.value;
}

/** "Pace, day start and evening style", for a group with nothing saved in it yet. */
function listed(labels: string[]): string {
  const words = labels.map((label) => label.charAt(0).toLowerCase() + label.slice(1));
  return words.length < 2 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words.at(-1)}`;
}

function FieldValue({ field }: { field: ProfilePreferenceField }) {
  return (
    <div>
      <dt className="text-[14px] text-text-muted">{field.label}</dt>
      <dd className={cn("mt-0.5 text-[16px] leading-[1.45]", field.value === "Not set" ? "text-text-muted" : "font-semibold text-text")}>
        {displayValue(field)}
      </dd>
      {field.source && field.source !== "unset" && field.updatedAt ? (
        <dd className="mt-0.5 text-[13px] text-text-muted">
          Updated {formatDay(field.updatedAt.slice(0, 10), true)}
        </dd>
      ) : null}
    </div>
  );
}

function EditableField({
  field,
  value,
  onChange,
}: {
  field: ProfilePreferenceField;
  value: PreferenceValue;
  onChange: (value: PreferenceValue) => void;
}) {
  const inputId = `preference-${field.id}`;
  const descriptionId = field.description ? `${inputId}-description` : undefined;
  const commonProps = {
    id: inputId,
    name: field.id,
    "aria-describedby": descriptionId,
  };

  return (
    <div className="grid content-start gap-2">
      <Label htmlFor={inputId}>
        {field.label}
      </Label>
      {field.type === "select" ? (
        <NativeSelect
          {...commonProps}
          value={String(value)}
          onChange={(event) => onChange(event.target.value)}
        >
          {(field.options ?? []).map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </NativeSelect>
      ) : (
        <Input
          {...commonProps}
          type={field.type}
          value={Array.isArray(value) ? value.join(", ") : String(value)}
          onChange={(event) =>
            onChange(field.type === "number" ? Number(event.target.value) : event.target.value)
          }
        />
      )}
      {field.description && (
        <p id={descriptionId} className="text-[14px] leading-[1.5] text-text-muted">
          {field.description}
        </p>
      )}
    </div>
  );
}

export function PreferenceGroupCard({
  group,
  onSave,
  onReset,
  onRemove,
}: PreferenceGroupCardProps) {
  const Icon = ICONS[group.id] ?? SlidersHorizontalIcon;
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<PreferenceDraft>(() => initialDraft(group));
  const [confirmation, setConfirmation] = useState<"reset" | "remove" | null>(null);
  const [saving, setSaving] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const startEditing = () => {
    setDraft(initialDraft(group));
    setEditing(true);
  };

  const cancelEditing = () => {
    setDraft(initialDraft(group));
    setEditing(false);
  };

  const confirmAction = async () => {
    if (!confirmation) return false;
    setConfirming(true);
    const saved = confirmation === "reset"
      ? await onReset(group.id)
      : await onRemove(group.id);
    setConfirming(false);
    if (saved) {
      setConfirmation(null);
      setEditing(false);
    }
    return saved;
  };

  return (
    <article aria-labelledby={`${group.id}-title`} className="flex h-full flex-col rounded-lg border border-border bg-surface p-5 sm:p-7">
      <div className="flex items-start gap-4">
        <span aria-hidden="true" className="grid size-11 shrink-0 place-items-center rounded-md bg-accent-1 text-primary"><Icon className="size-[22px]" /></span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2 id={`${group.id}-title`} className="text-h3 font-semibold leading-[1.2] tracking-[-0.02em] text-text">{group.title}</h2>
            <span className={cn("rounded-full px-2.5 py-0.5 text-[13px] font-medium", statusClasses[group.updateStatus])} aria-label={`Source: ${getPreferenceSourceLabel(group.source)}`}>
              {getPreferenceSourceLabel(group.source)}
            </span>
            {group.updateStatus === "pending" || group.updateStatus === "needs-review" ? (
              <span className="text-[14px] text-text-muted" aria-label={`Update status: ${getPreferenceStatusLabel(group.updateStatus)}`}>{getPreferenceStatusLabel(group.updateStatus)}</span>
            ) : null}
          </div>
          <p className="mt-1 text-[15px] leading-[1.55] text-text-muted">{group.description}</p>
        </div>
      </div>

      {editing ? (
        <div className="mt-6 grid gap-5 sm:grid-cols-2">
          {group.fields.map((field) => (
            <EditableField
              key={field.id}
              field={field}
              value={draft[field.id] ?? ""}
              onChange={(value) => setDraft((current) => ({ ...current, [field.id]: value }))}
            />
          ))}
        </div>
      ) : group.fields.every((field) => field.value === "Not set") ? (
        <p className="mt-6 max-w-[56ch] text-[15px] leading-[1.6] text-text">Covers {listed(group.fields.map((field) => field.label))}.</p>
      ) : (
        <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-4">
          {group.fields.map((field) => <FieldValue key={field.id} field={field} />)}
        </dl>
      )}

      <div className="mt-auto flex flex-wrap gap-2 pt-7">
        {editing ? (
          <>
            <Button
              type="button"
              disabled={saving}
              onClick={() => {
                setSaving(true);
                void Promise.resolve(onSave(group.id, draft)).then((saved) => {
                  if (saved) setEditing(false);
                }).finally(() => setSaving(false));
              }}
            >
              {saving ? "Saving…" : "Save changes"}
            </Button>
            <Button type="button" variant="outline" onClick={cancelEditing}>Cancel</Button>
          </>
        ) : (
          <>
            <Button type="button" variant="outline" onClick={startEditing}>Edit group</Button>
            <Button type="button" variant="ghost" aria-label={`Reset ${group.title}`} onClick={() => setConfirmation("reset")}>Reset</Button>
            {group.canRemove !== false ? <Button type="button" variant="ghost" aria-label={`Remove ${group.title}`} onClick={() => setConfirmation("remove")}>Remove</Button> : null}
          </>
        )}
      </div>
      <PreferenceConfirmationDialog
        action={confirmation}
        groupTitle={group.title}
        onCancel={() => setConfirmation(null)}
        onConfirm={confirmAction}
        confirming={confirming}
      />
    </article>
  );
}
