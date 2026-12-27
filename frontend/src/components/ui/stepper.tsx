"use client"

import { MinusIcon, PlusIcon } from "lucide-react"

import { CELL_INPUT, FieldCell } from "@/components/ui/field-cell"
import { cn } from "@/lib/utils"

const STEP = "grid size-11 cursor-pointer place-items-center rounded-full border border-text-faint bg-surface text-text press hover:border-primary hover:bg-accent-2 hover:text-primary active:scale-95 disabled:cursor-not-allowed disabled:opacity-35"

/** A small count. Press plus or minus, or type it. */
function Stepper({ id, label, value, min, max, onChange, error, icon, disabled, className }: {
  id: string
  label: string
  value: number | null
  min: number
  max: number
  onChange: (value: number | null) => void
  error?: string
  icon?: React.ReactNode
  disabled?: boolean
  className?: string
}) {
  const move = (by: number) => onChange(Math.min(max, Math.max(min, (value ?? min - by) + by)))
  return (
    <FieldCell
      id={id}
      label={label}
      error={error}
      icon={icon}
      className={className}
      trailing={
        <span className="flex gap-1.5">
          <button type="button" className={STEP} disabled={disabled || value === null || value <= min} onClick={() => move(-1)} aria-label={`Fewer: ${label.toLowerCase()}`}><MinusIcon aria-hidden="true" className="size-4" /></button>
          <button type="button" className={STEP} disabled={disabled || (value !== null && value >= max)} onClick={() => move(1)} aria-label={`More: ${label.toLowerCase()}`}><PlusIcon aria-hidden="true" className="size-4" /></button>
        </span>
      }
    >
      <input
        id={id}
        type="number"
        inputMode="numeric"
        min={min}
        max={max}
        value={value ?? ""}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value === "" ? null : Number(event.target.value))}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-note` : undefined}
        className={cn(CELL_INPUT)}
      />
    </FieldCell>
  )
}

export { Stepper }
