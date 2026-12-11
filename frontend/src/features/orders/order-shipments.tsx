import { ExternalLink, Truck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDate } from "@/lib/format";

function formatDateTime(iso: string): string {
  const d = new Date(iso.replace(" ", "T"));
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}
import type { OrderDetail, ShipmentStatus } from "@/types/commerce";

const TONE: Partial<Record<ShipmentStatus, "default" | "secondary" | "destructive" | "outline">> = {
  Delivered: "default",
  "Delivery Failed": "destructive",
  RTO: "destructive",
  Lost: "destructive",
};

function safeUrl(url: string | null): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "https:" || u.protocol === "http:" ? u.toString() : null;
  } catch {
    return null;
  }
}

/** Shipments to the customer. An order can arrive in several parcels (own stock and suppliers). */
export function OrderShipments({ order }: { order: Pick<OrderDetail, "shipments" | "items"> }) {
  if (!order.shipments.length) return null;
  const names = new Map(order.items.map((i) => [i.id, `${i.product.name}${i.eye !== "N/A" ? ` (${i.eye === "Right" ? "R" : "L"})` : ""}`]));
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Truck className="size-5" aria-hidden />
          {order.shipments.length > 1 ? `${order.shipments.length} parcels` : "Shipment"}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        {order.shipments.map((s, n) => {
          const link = safeUrl(s.tracking_url);
          const latest = s.events.at(-1);
          return (
            <section key={s.id} aria-label={`Parcel ${n + 1}`} className="space-y-2 border-b pb-5 text-sm last:border-0 last:pb-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium">
                  {order.shipments.length > 1 && <span className="text-muted-foreground">Parcel {n + 1} · </span>}
                  {s.carrier} · <span className="tabular-nums">{s.tracking_number}</span>
                </p>
                <Badge variant={TONE[s.status] ?? "secondary"}>{s.status}</Badge>
              </div>
              <p className="text-xs text-muted-foreground">
                {s.items.map((i) => `${names.get(i.id) ?? "Item"} × ${i.qty}`).join(", ")}
              </p>
              <p className="text-muted-foreground">
                {s.delivered_on
                  ? `Delivered ${formatDate(s.delivered_on)}`
                  : s.expected_delivery
                    ? `Expected by ${formatDate(s.expected_delivery)}`
                    : s.dispatched_on
                      ? `Dispatched ${formatDate(s.dispatched_on)}`
                      : null}
                {latest?.location && !s.delivered_on ? ` · Last seen ${latest.location}` : ""}
              </p>
              {link && (
                <a href={link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                  Track with {s.carrier} <ExternalLink className="size-3.5" aria-hidden />
                </a>
              )}
              {s.events.length > 0 && (
                <details className="group">
                  <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Tracking history ({s.events.length})</summary>
                  <ol className="mt-2 space-y-1.5 border-l pl-4">
                    {[...s.events].reverse().map((e, k) => (
                      <li key={`${e.at}-${k}`} className="relative text-xs">
                        <span className="absolute -left-[1.3rem] top-1 size-2 rounded-full bg-border group-open:bg-primary/60" aria-hidden />
                        <span className="font-medium">{e.status}</span>
                        {e.location && <span className="text-muted-foreground"> · {e.location}</span>}
                        <span className="block text-muted-foreground">{formatDateTime(e.at)}</span>
                      </li>
                    ))}
                  </ol>
                </details>
              )}
            </section>
          );
        })}
      </CardContent>
    </Card>
  );
}
