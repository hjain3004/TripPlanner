import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

/** One answer of a trip: a small name above a large value, and the whole box is the target. */
function FieldCell({ id, label, hint, error, note, icon, trailing, children, className }: {
  id: string
  label: string
  /** A few words after the name, such as how long the trip is. */
  hint?: string
  error?: string
  note?: ReactNode
  icon?: ReactNode
  trailing?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <div className={className}>
      <div
        data-slot="field-cell"
        className={cn(
          "relative flex min-h-[78px] items-center gap-3 rounded-lg border bg-surface pl-4 pr-3 transition-[border-color,box-shadow] dur-fast focus-within:border-primary focus-within:ring-3 focus-within:ring-ring/25 has-[input:disabled]:opacity-60",
          error ? "border-danger" : "border-text-faint hover:border-primary"
        )}
      >
        {icon ? <span aria-hidden="true" data-slot="field-icon" className="text-text-muted [&_svg]:size-5">{icon}</span> : null}
        <div className="min-w-0 flex-1">
          <label htmlFor={id} className="block text-[14px] font-medium leading-tight text-text-muted before:absolute before:inset-0 before:cursor-text">{label}{hint ? <span className="font-semibold text-primary">, {hint}</span> : null}</label>
          <div className="relative mt-0.5">{children}</div>
        </div>
        {trailing ? <div className="relative flex shrink-0 items-center">{trailing}</div> : null}
      </div>
      {error ? <p id={`${id}-note`} role="alert" className="mt-1.5 text-[14px] font-medium text-danger">{error}</p>
        : note ? <div id={`${id}-note`} className="mt-1.5 text-[14px] text-text-muted">{note}</div> : null}
    </div>
  )
}

/** The bare input inside a cell: the cell draws the box and the focus ring. */
const CELL_INPUT = "block w-full min-w-0 truncate bg-transparent text-[20px] font-semibold leading-[1.3] tracking-[-0.018em] text-text tabular-nums outline-none placeholder:font-medium placeholder:text-text-muted"

export { FieldCell, CELL_INPUT }
