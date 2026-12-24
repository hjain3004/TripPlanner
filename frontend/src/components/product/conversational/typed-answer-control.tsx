"use client";

import { useId, useState } from "react";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { TripEssentialsControl } from "./trip-essentials-control";
import type {
  AnswerValue,
  ChoiceOption,
  ControlDefinition,
  MultiSelectControl,
  StructuredAnswerValue,
} from "./conversational-types";

interface TypedAnswerControlProps {
  control: ControlDefinition;
  value: AnswerValue;
  onChange: (value: AnswerValue) => void;
  disabled?: boolean;
  label: string;
  describedBy?: string;
}

const NO_PREFERENCE: ChoiceOption = {
  value: "no_preference",
  label: "No preference — choose for me",
  description: "I’ll keep this decision flexible.",
};

function structuredValue(value: AnswerValue): StructuredAnswerValue {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value : {};
}

function updateStructured(value: AnswerValue, key: string, next: string | number | boolean | string[] | number[]): StructuredAnswerValue {
  return { ...structuredValue(value), [key]: next };
}

function optionsWithDelegation(control: MultiSelectControl | Extract<ControlDefinition, { kind: "single-select" }>): ChoiceOption[] {
  if (!control.allowNoPreference || control.options.some((option) => option.value === NO_PREFERENCE.value)) {
    return control.options;
  }
  return [...control.options, NO_PREFERENCE];
}

function ChoiceCard({
  option,
  checked,
  type,
  name,
  onChange,
  disabled,
}: {
  option: ChoiceOption;
  checked: boolean;
  type: "radio" | "checkbox";
  name: string;
  onChange: () => void;
  disabled?: boolean;
}) {
  return (
    <label
      className={cn(
        "press flex min-h-[60px] gap-3 rounded-md border bg-surface px-4 py-3.5 transition-[background-color,border-color] has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-primary",
        checked ? "border-primary bg-accent-2" : "border-text-faint hover:border-primary",
        option.description ? "items-start" : "items-center",
        disabled ? "cursor-not-allowed opacity-60" : "cursor-pointer",
      )}
    >
      <input
        className={cn("size-[18px] shrink-0 accent-primary outline-none", option.description && "mt-0.5")}
        type={type}
        name={name}
        value={option.value}
        checked={checked}
        onChange={onChange}
        disabled={disabled}
      />
      <span className="min-w-0">
        <span className="block text-[16px] font-semibold leading-snug text-text">{option.label}</span>
        {option.description ? <span className="mt-1 block text-[14px] leading-[1.5] text-text-muted">{option.description}</span> : null}
      </span>
    </label>
  );
}

const CONSTRAINT_LABELS: Record<string, string> = {
  dietary: "Food you can’t or don’t eat",
  accessibility: "Access needs",
  exclusions: "Things to leave out",
  immovable_events: "Fixed events, with day and time",
};

/** Commas separate items, but the box keeps exactly what was typed. */
function ListInput({ id, label, items, disabled, onChange }: { id: string; label: string; items: unknown; disabled?: boolean; onChange: (items: string[]) => void }) {
  const [text, setText] = useState(Array.isArray(items) ? items.join(", ") : "");
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block text-[15px] font-semibold text-text">{label}</label>
      <Input
        id={id}
        type="text"
        value={text}
        placeholder="Separate with commas"
        disabled={disabled}
        onChange={(event) => { setText(event.target.value); onChange(event.target.value.split(",").map((item) => item.trim()).filter(Boolean)); }}
      />
    </div>
  );
}

export function TypedAnswerControl({
  control,
  value,
  onChange,
  disabled = false,
  label,
  describedBy,
}: TypedAnswerControlProps) {
  const generatedId = useId();
  const inputId = `answer-${generatedId}`;
  const descriptionProps = describedBy ? { "aria-describedby": describedBy } : undefined;

  if (control.kind === "single-select") {
    const selected = typeof value === "string" ? value : "";
    return (
      <fieldset className="space-y-3" aria-label={label} {...descriptionProps}>
        <legend className="sr-only">{label}</legend>
        <div className="grid gap-3 sm:grid-cols-2" role="radiogroup">
          {optionsWithDelegation(control).map((option) => (
            <ChoiceCard
              key={option.value}
              option={option}
              checked={selected === option.value}
              type="radio"
              name={inputId}
              onChange={() => onChange(option.value)}
              disabled={disabled}
            />
          ))}
        </div>
      </fieldset>
    );
  }

  if (control.kind === "multi-select") {
    const selected = Array.isArray(value) ? value : [];
    const toggle = (option: ChoiceOption) => {
      if (option.value === NO_PREFERENCE.value) {
        onChange([NO_PREFERENCE.value]);
        return;
      }
      const next = selected.includes(option.value)
        ? selected.filter((item) => item !== option.value)
        : [...selected.filter((item) => item !== NO_PREFERENCE.value), option.value];
      if (control.maxSelections && next.length > control.maxSelections) return;
      onChange(next);
    };
    return (
      <fieldset className="space-y-3" aria-label={label} {...descriptionProps}>
        <legend className="sr-only">{label}</legend>
        <div className="grid gap-3 sm:grid-cols-2" role="group">
          {optionsWithDelegation(control).map((option) => (
            <ChoiceCard
              key={option.value}
              option={option}
              checked={selected.includes(option.value)}
              type="checkbox"
              name={inputId}
              onChange={() => toggle(option)}
              disabled={disabled}
            />
          ))}
        </div>
        {control.maxSelections ? (
          <p className="text-[14px] text-text-muted">
            Choose up to {control.maxSelections}
          </p>
        ) : null}
      </fieldset>
    );
  }

  if (control.kind === "party") {
    const party = structuredValue(value);
    const selected = typeof party.purpose === "string" ? party.purpose : "";
    const children = Array.isArray(party.children_ages) ? party.children_ages.join(", ") : "";
    return (
      <fieldset className="space-y-4" aria-label={label} {...descriptionProps}>
        <legend className="sr-only">{label}</legend>
        <div className="grid gap-3 sm:grid-cols-2" role="radiogroup">
          {control.options.map((option) => (
            <ChoiceCard
              key={option.value}
              option={option}
              checked={selected === option.value}
              type="radio"
              name={inputId}
              onChange={() => onChange({
                ...structuredValue(value),
                purpose: option.value,
                adults: typeof party.adults === "number" && party.adults > 0 ? party.adults : control.defaultAdults,
                children_ages: Array.isArray(party.children_ages) ? party.children_ages : [],
              })}
              disabled={disabled}
            />
          ))}
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor={`${inputId}-adults`} className="mb-1.5 block text-[15px] font-semibold text-text">Adults</label>
            <Input
              id={`${inputId}-adults`}
              type="number"
              min={1}
              max={20}
              value={typeof party.adults === "number" ? party.adults : control.defaultAdults}
              onChange={(event) => onChange(updateStructured(value, "adults", Number(event.target.value) || 1))}
              disabled={disabled}
            />
          </div>
          <div>
            <label htmlFor={`${inputId}-children`} className="mb-1.5 block text-[15px] font-semibold text-text">Children’s ages</label>
            <Input
              id={`${inputId}-children`}
              type="text"
              inputMode="numeric"
              placeholder="e.g. 4, 9"
              value={children}
              onChange={(event) => onChange(updateStructured(value, "children_ages", event.target.value.split(",").map((item) => Number(item.trim())).filter((age) => Number.isInteger(age) && age >= 0)))}
              disabled={disabled}
            />
          </div>
        </div>
      </fieldset>
    );
  }

  if (control.kind === "hard-constraints") {
    const constraints = structuredValue(value);
    const has = constraints.has_constraints;
    return (
      <fieldset className="space-y-4" aria-label={label} {...descriptionProps}>
        <legend className="sr-only">{label}</legend>
        <div className="grid gap-3 sm:grid-cols-2" role="radiogroup">
          <ChoiceCard type="radio" name={inputId} option={{ value: "none", label: "Nothing to plan around" }} checked={has === false} onChange={() => onChange({ has_constraints: false })} disabled={disabled} />
          <ChoiceCard type="radio" name={inputId} option={{ value: "some", label: "Yes, there are some" }} checked={has === true} onChange={() => onChange(updateStructured(value, "has_constraints", true))} disabled={disabled} />
        </div>
        {has === true ? (
          <div className="grid gap-4 sm:grid-cols-2">
            {control.fields.filter((field) => field !== "has_constraints").map((field) => (
              <ListInput key={field} id={`${inputId}-${field}`} label={CONSTRAINT_LABELS[field] ?? field.replaceAll("_", " ")} items={constraints[field]} disabled={disabled} onChange={(items) => onChange(updateStructured(value, field, items))} />
            ))}
          </div>
        ) : null}
      </fieldset>
    );
  }

  if (control.kind === "trip-essentials") {
    return <TripEssentialsControl id={inputId} label={label} value={structuredValue(value)} onChange={onChange} disabled={disabled} describedBy={describedBy} />;
  }

  if (control.kind === "slider") {
    const sliderValue = typeof value === "number" ? value : control.min;
    return (
      <div className="space-y-3">
        <label htmlFor={inputId} className="sr-only">{label}</label>
        <div className="flex items-center gap-3">
          <input
            id={inputId}
            className="h-3 min-h-[44px] w-full accent-primary"
            type="range"
            min={control.min}
            max={control.max}
            step={control.step ?? 1}
            value={sliderValue}
            onChange={(event) => onChange(Number(event.target.value))}
            disabled={disabled}
            {...descriptionProps}
          />
          <output className="min-w-[5rem] text-right text-[16px] font-semibold tabular-nums text-text" htmlFor={inputId}>
            {sliderValue}{control.unit ? ` ${control.unit}` : ""}
          </output>
        </div>
        <div className="flex justify-between gap-4 text-[14px] text-text-muted" aria-hidden="true">
          <span>{control.minLabel ?? control.min}</span>
          <span>{control.maxLabel ?? control.max}</span>
        </div>
      </div>
    );
  }

  if (control.kind === "date") {
    return (
      <div>
        <label htmlFor={inputId} className="sr-only">{label}</label>
        <Input
          id={inputId}
          type="date"
          value={typeof value === "string" ? value : ""}
          min={control.min}
          max={control.max}
          onChange={(event) => onChange(event.target.value)}
          disabled={disabled}
          {...descriptionProps}
        />
      </div>
    );
  }

  if (control.kind === "number") {
    return (
      <div className="flex items-center gap-3">
        <label htmlFor={inputId} className="sr-only">{label}</label>
        <Input
          id={inputId}
          type="number"
          inputMode="numeric"
          value={typeof value === "number" ? value : ""}
          min={control.min}
          max={control.max}
          step={control.step ?? 1}
          onChange={(event) => onChange(event.target.value === "" ? null : Number(event.target.value))}
          disabled={disabled}
          {...descriptionProps}
          className="max-w-[14rem] tabular-nums"
        />
        {control.unit ? <span className="text-sm text-text-muted">{control.unit}</span> : null}
      </div>
    );
  }

  return (
    <div>
      <label htmlFor={inputId} className="sr-only">{label}</label>
      <Textarea
        id={inputId}
        value={typeof value === "string" ? value : ""}
        placeholder={control.placeholder}
        maxLength={control.maxLength}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        {...descriptionProps}
        className="min-h-[112px]"
      />
      {control.maxLength ? (
        <p className="mt-2 text-right text-[14px] tabular-nums text-text-muted">
          {typeof value === "string" ? value.length : 0}/{control.maxLength}
        </p>
      ) : null}
    </div>
  );
}
