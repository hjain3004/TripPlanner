import { wholeMoney } from "@/lib/plan/money";

interface CountUpProps {
  valueMinor: number;
  currency?: string;
}

export function CountUp({ valueMinor, currency = "INR" }: CountUpProps) {
  return <span className="tabular-nums" data-motion="count-up">{wholeMoney(valueMinor, currency)}</span>;
}
