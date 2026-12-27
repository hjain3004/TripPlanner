import { cn } from "@/lib/utils";

type TrustChipVariant = "verified" | "warning" | "needs-verification";

interface TrustChipProps {
  variant: TrustChipVariant;
  label: string;
  /** The exact record this is about, for anyone checking it. */
  title?: string;
}

const variantStyles: Record<TrustChipVariant, string> = {
  /* token-lint-disable-next-line no-dead-classes -- arbitrary opacity values compile to direct CSS values, not class names */
  verified: "bg-success/15 text-success-text",
  /* token-lint-disable-next-line no-dead-classes -- arbitrary opacity values compile to direct CSS values, not class names */
  warning: "bg-warning/20 text-warning-text",
  // text-text, not text-text-muted: this chip is AA small text, which needs
  // 4.5:1, and muted text on a tint has failed aXe before. Pinned in tests/contrast.test.ts.
  "needs-verification": "bg-accent-1 text-text",
};

export function TrustChip({ variant, label, title }: TrustChipProps) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[13px] font-medium leading-tight",
        variantStyles[variant]
      )}
    >
      {label}
    </span>
  );
}
