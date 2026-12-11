import { Separator } from "@/components/ui/separator";
import { formatINR } from "@/lib/format";
import type { CartTotals } from "@/types/commerce";

function Row({ label, value, tone }: { label: React.ReactNode; value: string; tone?: "saving" | "muted" }) {
  return (
    <div
      className={
        tone === "saving"
          ? "flex justify-between text-emerald-700 dark:text-emerald-400"
          : tone === "muted"
            ? "flex justify-between text-xs text-muted-foreground"
            : "flex justify-between"
      }
    >
      <span>{label}</span>
      <span className="tabular-nums">{value}</span>
    </div>
  );
}

/** Server-computed totals. Shows the GST split once a delivery address fixes the place of supply. */
export function TotalsList({ totals, totalLabel = "Total" }: { totals: CartTotals; totalLabel?: string }) {
  const { gst } = totals;
  return (
    <div className="space-y-2 text-sm">
      <Row label="Subtotal" value={formatINR(totals.subtotal)} />
      {totals.savings_on_mrp > 0 && <Row label="Savings on MRP" value={`−${formatINR(totals.savings_on_mrp)}`} tone="saving" />}
      {totals.discount_amount > 0 && (
        <Row label={`Coupon${totals.coupon ? ` (${totals.coupon})` : ""}`} value={`−${formatINR(totals.discount_amount)}`} tone="saving" />
      )}
      <Row label="Shipping" value={totals.shipping_charge === 0 ? "Free" : formatINR(totals.shipping_charge)} />
      {totals.cod_charge > 0 && <Row label="Cash on delivery fee" value={formatINR(totals.cod_charge)} />}
      <Separator />
      <div className="flex justify-between text-base font-semibold">
        <span>{totalLabel}</span>
        <span className="tabular-nums">{formatINR(totals.grand_total)}</span>
      </div>
      {gst.type === "CGST+SGST" && (
        <>
          <Row label="Includes CGST" value={`₹${gst.cgst.toFixed(2)}`} tone="muted" />
          <Row label="Includes SGST" value={`₹${gst.sgst.toFixed(2)}`} tone="muted" />
        </>
      )}
      {gst.type === "IGST" && <Row label="Includes IGST" value={`₹${gst.igst.toFixed(2)}`} tone="muted" />}
      {!gst.type && <p className="text-xs text-muted-foreground">Prices include GST.</p>}
    </div>
  );
}
