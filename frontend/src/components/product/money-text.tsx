import { localeOf } from "@/lib/plan/money";

interface MoneyTextProps {
  minor: number;
  currency: string;
  className?: string;
}

export function MoneyText({ minor, currency, className }: MoneyTextProps) {
  const major = minor / 100;
  const formatted = new Intl.NumberFormat(localeOf(currency), {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(major);

  return <span className={`tabular-nums ${className ?? ""}`}>{formatted}</span>;
}
