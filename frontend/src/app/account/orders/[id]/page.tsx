import { CheckCircle2 } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ProductImage } from "@/components/common/product-image";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { CancelOrderButton } from "@/features/orders/cancel-order-button";
import { OrderReturns } from "@/features/orders/order-returns";
import { OrderShipments } from "@/features/orders/order-shipments";
import { ReturnItemsButton } from "@/features/orders/return-items-button";
import { OrderStatusBadge, orderStatusLabel } from "@/features/orders/status-badge";
import { OrderRxPanel } from "@/features/prescriptions/order-rx-panel";
import { describeParams, formatDate, formatINR } from "@/lib/format";
import { FrappeError, sessionGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { OrderDetail } from "@/types/commerce";

export const metadata: Metadata = { title: "Order details", robots: { index: false } };

function Money({ label, value, muted }: { label: string; value: number; muted?: boolean }) {
  return (
    <div className={muted ? "flex justify-between text-xs text-muted-foreground" : "flex justify-between"}>
      <span>{label}</span>
      <span className="tabular-nums">{muted ? `₹${value.toFixed(2)}` : formatINR(value)}</span>
    </div>
  );
}

export default async function OrderPage({ params, searchParams }: PageProps<"/account/orders/[id]">) {
  const { id } = await params;
  const placed = (await searchParams).placed === "1";
  let order: OrderDetail;
  try {
    order = (await sessionGet<OrderDetail>(endpoints.orders.get, { order: id })).data;
  } catch (e) {
    if (e instanceof FrappeError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  const t = order.totals;

  return (
    <>
      {placed && (
        <div className="flex gap-3 rounded-xl border border-emerald-300 bg-emerald-50 p-4 dark:border-emerald-800 dark:bg-emerald-950/40">
          <CheckCircle2 className="size-6 shrink-0 text-emerald-600" aria-hidden />
          <div className="space-y-1 text-sm">
            <p className="font-semibold">Thank you! Your order {order.id} is placed.</p>
            <p className="text-muted-foreground">We&apos;ve sent the details to your email. Pay {formatINR(t.grand_total)} on delivery.</p>
          </div>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Order {order.id}</h1>
          <p className="text-sm text-muted-foreground">Placed on {formatDate(order.order_date)}</p>
        </div>
        <div className="flex items-center gap-3">
          {order.can_cancel && <CancelOrderButton orderId={order.id} />}
          {order.can_return && <ReturnItemsButton order={order} />}
          <OrderStatusBadge status={order.status} />
        </div>
      </div>

      <OrderRxPanel order={order} />

      <OrderShipments order={order} />

      <OrderReturns order={order} />

      <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <Card>
          <CardHeader><CardTitle>Items</CardTitle></CardHeader>
          <CardContent className="divide-y">
            {order.items.map((i) => (
              <div key={i.id} className="flex gap-3 py-3 text-sm first:pt-0">
                <ProductImage src={i.product.image} alt={i.product.name} className="size-16 shrink-0 rounded-lg border" sizes="64px" />
                <div className="min-w-0 flex-1 space-y-0.5">
                  <Link href={`/products/${i.product.slug}`} className="font-medium hover:text-primary">{i.product.name}</Link>
                  {i.eye !== "N/A" && <p className="text-xs font-medium text-primary">{i.eye === "Right" ? "Right eye (OD)" : "Left eye (OS)"}</p>}
                  <p className="text-xs text-muted-foreground">{describeParams(i)}</p>
                  <p className="text-xs text-muted-foreground">Qty {i.qty} × {formatINR(i.unit_price)} · GST {i.gst_rate}%</p>
                </div>
                <span className="font-medium tabular-nums">{formatINR(i.amount)}</span>
              </div>
            ))}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader><CardTitle>Payment</CardTitle></CardHeader>
            <CardContent className="space-y-2 text-sm">
              <Money label="Subtotal" value={t.subtotal} />
              {t.discount_amount > 0 && <Money label={`Coupon${order.coupon ? ` (${order.coupon})` : ""}`} value={-t.discount_amount} />}
              <div className="flex justify-between"><span>Shipping</span><span className="tabular-nums">{t.shipping_charge ? formatINR(t.shipping_charge) : "Free"}</span></div>
              {t.cod_charge > 0 && <Money label="Cash on delivery fee" value={t.cod_charge} />}
              <Separator />
              <div className="flex justify-between font-semibold"><span>Total</span><span className="tabular-nums">{formatINR(t.grand_total)}</span></div>
              <Money label="Taxable value" value={t.taxable_amount} muted />
              {t.cgst > 0 && <Money label="CGST" value={t.cgst} muted />}
              {t.sgst > 0 && <Money label="SGST" value={t.sgst} muted />}
              {t.igst > 0 && <Money label="IGST" value={t.igst} muted />}
              <p className="pt-1 text-xs text-muted-foreground">
                {order.payment_method === "COD" ? "Cash on delivery" : order.payment_method} · {order.payment_status}
              </p>
            </CardContent>
          </Card>
          {order.shipping_address && (
            <Card>
              <CardHeader><CardTitle>Delivery address</CardTitle></CardHeader>
              <CardContent className="whitespace-pre-line text-sm text-muted-foreground">{order.shipping_address}</CardContent>
            </Card>
          )}
          <Card>
            <CardHeader><CardTitle>Status</CardTitle></CardHeader>
            <CardContent>
              <ol className="space-y-2 text-sm">
                {order.history
                  .filter((h, i, all) => i === 0 || orderStatusLabel(h.status) !== orderStatusLabel(all[i - 1].status))
                  .map((h) => (
                  <li key={`${h.status}-${h.at}`} className="flex justify-between gap-2">
                    <span>{orderStatusLabel(h.status)}</span>
                    <span className="text-muted-foreground">{formatDate(h.at)}</span>
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}
