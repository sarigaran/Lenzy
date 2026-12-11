import { Package } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { OrderStatusBadge } from "@/features/orders/status-badge";
import { formatDate, formatINR } from "@/lib/format";
import { sessionGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { OrderSummaryRow } from "@/types/commerce";

export const metadata: Metadata = { title: "Orders", robots: { index: false } };

export default async function OrdersPage({ searchParams }: PageProps<"/account/orders">) {
  const sp = await searchParams;
  const page = Math.max(1, Number(sp.page) || 1);
  const { data: orders, meta } = await sessionGet<OrderSummaryRow[]>(endpoints.orders.list, { page, page_size: 20 });
  const pages = meta ? Math.ceil(meta.total / meta.page_size) : 1;

  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Orders</h1>
      {orders.length === 0 ? (
        <EmptyState
          icon={Package}
          title="No orders yet"
          description="Once you place an order you can track it, download invoices and request returns here."
          action={<Button asChild variant="outline"><Link href="/products">Browse lenses</Link></Button>}
        />
      ) : (
        <div className="space-y-3">
          {orders.map((o) => (
            <Link key={o.id} href={`/account/orders/${o.id}`} className="block">
              <Card className="transition-colors hover:border-primary/50">
                <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-6 text-sm">
                  <div className="space-y-1">
                    <p className="font-medium">{o.id}</p>
                    <p className="text-muted-foreground">
                      {formatDate(o.order_date)} · {o.item_count} item{o.item_count === 1 ? "" : "s"}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <OrderStatusBadge status={o.status} />
                    <span className="font-semibold tabular-nums">{formatINR(o.grand_total)}</span>
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))}
          {pages > 1 && (
            <div className="flex justify-between">
              <Button asChild variant="outline" size="sm" className={page <= 1 ? "invisible" : ""}>
                <Link href={`/account/orders?page=${page - 1}`}>Newer</Link>
              </Button>
              <Button asChild variant="outline" size="sm" className={page >= pages ? "invisible" : ""}>
                <Link href={`/account/orders?page=${page + 1}`}>Older</Link>
              </Button>
            </div>
          )}
        </div>
      )}
    </>
  );
}
