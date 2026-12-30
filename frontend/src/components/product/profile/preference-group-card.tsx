"use client";

import { useState } from "react";
import { CoverImage } from "@/components/product/city-cover";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { formatDay } from "@/lib/plan/dates";
import type { SceneName } from "@/lib/scenes/scenes";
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

/** Each part of a trip is found again by its picture: a high view, a room, a morning, a table, an easy path, a far city. */
const PICTURES: Record<string, SceneName> = {
  flight: "manhattan",
  stay: "tearoom",
  rhythm: "sunrise",
  experiences: "dinner",
  constraints: "supertrees",
  optimization: "marina",
};

const statusClasses: Record<ProfilePreferenceGroup["updateStatus"], string> = {
  saved: "bg-surface text-success-text",
  pending: "bg-surface text-warning-text",
  "needs-review": "bg-accent-2 text-text",
  "not-set": "bg-surface text-text",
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
      <Label id={`${inputId}-label`} htmlFor={inputId}>
        {field.label}
      </Label>
      {field.type === "select" ? (
        <Picker
          {...commonProps}
          aria-labelledby={`${inputId}-label ${inputId}`}
          value={String(value)}
          onChange={onChange}
          options={(field.options ?? []).map((option) => ({ value: option, label: option }))}
        />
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
  const unset = group.fields.every((field) => field.value === "Not set");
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
    <article aria-labelledby={`${group.id}-title`} className="flex h-full flex-col overflow-hidden rounded-xl border border-border bg-surface">
      <div className="cover on-deep relative isolate flex min-h-44 flex-col justify-end overflow-hidden bg-deep p-5 text-on-deep sm:px-7 sm:py-6">
        <CoverImage view={PICTURES[group.id] ?? "lake"} sizes="(min-width: 1024px) 600px, 100vw" className="-z-20" />
        <span aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2 id={`${group.id}-title`} className="text-[26px] font-medium leading-[1.15] tracking-[-0.03em]">{group.title}</h2>
            <span className={cn("rounded-full px-2.5 py-0.5 text-[13px] font-medium", statusClasses[group.updateStatus])} aria-label={`Source: ${getPreferenceSourceLabel(group.source)}`}>
              {getPreferenceSourceLabel(group.source)}
            </span>
            {group.updateStatus === "pending" || group.updateStatus === "needs-review" ? (
              <span className="text-[14px]" aria-label={`Update status: ${getPreferenceStatusLabel(group.updateStatus)}`}>{getPreferenceStatusLabel(group.updateStatus)}</span>
            ) : null}
          </div>
          <p className="mt-1 text-[15px] leading-[1.5]">{group.description}</p>
        </div>
      </div>

      <div className="flex flex-1 flex-col px-5 pb-5 sm:px-7 sm:pb-7">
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
      ) : unset ? (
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
            <Button type="button" variant="outline" onClick={startEditing} aria-label={`${unset ? "Set" : "Edit"} ${group.title}`}>{unset ? "Set these" : "Edit"}</Button>
            {unset ? null : <><Button type="button" variant="ghost" aria-label={`Reset ${group.title}`} onClick={() => setConfirmation("reset")}>Reset</Button>
            {group.canRemove !== false ? <Button type="button" variant="ghost" aria-label={`Remove ${group.title}`} onClick={() => setConfirmation("remove")}>Remove</Button> : null}</>}
          </>
        )}
      </div>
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
