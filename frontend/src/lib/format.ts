const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

export function formatINR(amount: number | null | undefined): string {
  return inr.format(Math.round(amount ?? 0));
}

export function formatPower(value: number | null | undefined): string {
  if (value === null || value === undefined) return "";
  if (value === 0) return "0.00";
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}`;
}

export function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function deliveryEstimate(days: number | null): string {
  if (days === null) return "Currently unavailable";
  const date = new Date();
  date.setDate(date.getDate() + days);
  return `Delivery by ${date.toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" })}`;
}
