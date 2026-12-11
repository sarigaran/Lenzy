import { ExternalLink, RotateCcw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatDate, formatINR } from "@/lib/format";
import type { OrderDetail, ReturnStatus } from "@/types/commerce";

const LABEL: Record<ReturnStatus, string> = {
  Requested: "Requested",
  Approved: "Approved",
  Rejected: "Not accepted",
  "Pickup Scheduled": "Pickup scheduled",
  Received: "Received",
  Inspected: "Checked",
  "Refund Initiated": "Refund in progress",
  Closed: "Closed",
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

export function OrderReturns({ order }: { order: Pick<OrderDetail, "returns" | "items"> }) {
  if (!order.returns.length) return null;
  const names = new Map(order.items.map((i) => [i.id, `${i.product.name}${i.eye !== "N/A" ? ` (${i.eye === "Right" ? "R" : "L"})` : ""}`]));
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><RotateCcw className="size-5" aria-hidden />Returns</CardTitle>
      </CardHeader>
      <CardContent className="space-y-5">
        {order.returns.map((r) => {
          const paid = r.refunds.find((x) => x.status === "Processed");
          const link = safeUrl(r.pickup?.tracking_url ?? null);
          return (
            <section key={r.id} aria-label={`Return ${r.id}`} className="space-y-1.5 border-b pb-5 text-sm last:border-0 last:pb-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium">{r.id} · {r.reason}</p>
                <Badge variant={r.status === "Rejected" ? "destructive" : r.status === "Closed" ? "default" : "secondary"}>{LABEL[r.status]}</Badge>
              </div>
              <p className="text-xs text-muted-foreground">
                Requested {formatDate(r.requested_on)} · {r.items.map((i) => `${names.get(i.id) ?? "Item"} × ${i.qty}`).join(", ")}
              </p>
              {r.pickup && (
                <p className="text-muted-foreground">
                  Pickup: {r.pickup.carrier} · {r.pickup.tracking_number}
                  {link && (
                    <a href={link} target="_blank" rel="noopener noreferrer" className="ml-2 inline-flex items-center gap-1 text-primary hover:underline">
                      Track <ExternalLink className="size-3.5" aria-hidden />
                    </a>
                  )}
                </p>
              )}
              {r.rejection_reason && <p role="status" className="rounded-md bg-muted p-2">{r.rejection_reason}</p>}
              {r.refund_amount != null && (
                <p>
                  Refund {formatINR(r.refund_amount)}
                  {paid ? ` · sent ${paid.processed_on ? formatDate(paid.processed_on) : ""}` : r.refunds.some((x) => x.status === "Pending") ? " · being processed" : ""}
                </p>
              )}
            </section>
          );
        })}
      </CardContent>
    </Card>
  );
}
