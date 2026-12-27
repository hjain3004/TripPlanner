"use client"

import * as React from "react"
import { CheckIcon, ChevronDownIcon } from "lucide-react"
import { Select as SelectPrimitive } from "radix-ui"

import { cn } from "@/lib/utils"

export interface PickerOption {
  value: string
  label: string
  /** A second line that helps to choose. */
  note?: string
  /** A small picture, card or icon in front. */
  media?: React.ReactNode
}

/** One choice from a short list, each with room for a picture and a line of help. For long lists use a search box. */
function Picker({ options, value, onChange, placeholder = "Choose one", disabled, required, name, className, ...trigger }: {
  options: readonly PickerOption[]
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
  required?: boolean
  name?: string
} & Omit<React.ComponentProps<typeof SelectPrimitive.Trigger>, "value" | "onChange" | "children" | "disabled" | "name">) {
  // The hidden form field behind the list reports "" when its options change. That is not a choice.
  const chosen = options.find((option) => option.value === value)
  return (
    <SelectPrimitive.Root value={value} onValueChange={(next) => { if (next) onChange(next) }} disabled={disabled} required={required} name={name}>
      <SelectPrimitive.Trigger
        data-slot="picker"
        className={cn(
          "group/picker flex min-h-14 w-full min-w-0 cursor-pointer items-center gap-3 rounded-lg border border-text-faint bg-surface py-2 pl-4 pr-3.5 text-left text-[17px] font-semibold tracking-[-0.01em] text-text outline-none transition-[border-color,box-shadow] dur-fast hover:border-primary focus-visible:border-primary focus-visible:ring-3 focus-visible:ring-ring/25 data-[state=open]:border-primary data-[state=open]:ring-3 data-[state=open]:ring-ring/25 disabled:cursor-not-allowed disabled:opacity-60 aria-invalid:border-danger",
          className
        )}
        {...trigger}
      >
        {chosen?.media ? <span aria-hidden="true" className="shrink-0">{chosen.media}</span> : null}
        <span className={cn("min-w-0 flex-1 truncate", !chosen && "font-medium text-text-muted")}>
          <SelectPrimitive.Value placeholder={placeholder}>{chosen?.label}</SelectPrimitive.Value>
        </span>
        <SelectPrimitive.Icon asChild>
          <ChevronDownIcon aria-hidden="true" className="size-5 shrink-0 text-text-muted transition-transform dur-fast group-data-[state=open]/picker:rotate-180" />
        </SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content
          position="popper"
          sideOffset={8}
          collisionPadding={12}
          className="popup z-50 max-h-[min(420px,var(--radix-select-content-available-height))] w-[max(var(--radix-select-trigger-width),240px)] max-w-[calc(100vw-24px)] origin-(--radix-select-content-transform-origin) overflow-hidden rounded-lg border border-border bg-surface text-text shadow-3"
        >
          <SelectPrimitive.Viewport className="p-1.5">
            {options.map((option) => (
              <SelectPrimitive.Item
                key={option.value}
                value={option.value}
                textValue={option.label}
                className="relative flex min-h-12 w-full cursor-pointer items-center gap-3 rounded-md py-2 pl-2.5 pr-10 text-[16px] outline-none select-none data-[highlighted]:bg-accent-2 data-[state=checked]:font-semibold data-[disabled]:opacity-50"
              >
                {option.media ? <span aria-hidden="true" className="shrink-0">{option.media}</span> : null}
                <span className="min-w-0">
                  <span className="block leading-snug"><SelectPrimitive.ItemText>{option.label}</SelectPrimitive.ItemText></span>
                  {option.note ? <span className="block text-[14px] font-normal leading-snug text-text-muted">{option.note}</span> : null}
                </span>
                <SelectPrimitive.ItemIndicator className="absolute right-3 text-primary"><CheckIcon aria-hidden="true" className="size-5" /></SelectPrimitive.ItemIndicator>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  )
}

export { Picker }
