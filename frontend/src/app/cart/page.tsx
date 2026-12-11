"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, ShoppingBag } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { CartLineItem } from "@/features/cart/cart-line-item";
import { CouponBox } from "@/features/cart/coupon-box";
import { TotalsList } from "@/features/checkout/totals-list";
import { useCart } from "@/hooks/use-cart";
import { formatINR } from "@/lib/format";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { StoreInfo } from "@/types/account";

export default function CartPage() {
  const cart = useCart();
  const { data: info } = useQuery({
    queryKey: ["store-info"],
    queryFn: async () => (await api.get<StoreInfo>(endpoints.content.storeInfo)).data,
    staleTime: 10 * 60_000,
    enabled: !cart.isServer,
  });

  if (cart.isLoading) return <div className="container-page py-16" aria-busy="true" />;

  if (cart.lines.length === 0) {
    return (
      <div className="container-page py-12">
        <EmptyState
          icon={ShoppingBag}
          title="Your cart is empty"
          description="Browse lenses by brand, type or power to get started."
          action={<Button asChild><Link href="/products">Shop lenses</Link></Button>}
        />
      </div>
    );
  }

  // guests see an estimate from the local cart; logged-in customers see server pricing
  const threshold = cart.totals?.free_shipping_threshold ?? info?.shipping.free_shipping_threshold ?? 0;
  const goods = cart.totals ? cart.totals.subtotal - cart.totals.discount_amount : cart.subtotal;
  const guestShipping = goods >= threshold ? 0 : (info?.shipping.default_shipping_charge ?? 0);
  const shipping = cart.totals?.shipping_charge ?? guestShipping;

  return (
    <div className="container-page py-8">
      <h1 className="mb-6 text-3xl font-semibold tracking-tight">Cart ({cart.count})</h1>
      <div className="grid gap-8 lg:grid-cols-[1fr_380px]">
        <div className="divide-y rounded-xl border px-4">
          {cart.lines.map((line) => (
            <CartLineItem
              key={line.id}
              line={line}
              disabled={cart.isMutating}
              onQtyChange={cart.updateQty}
              onRemove={cart.remove}
            />
          ))}
        </div>
        <Card className="h-fit lg:sticky lg:top-36">
          <CardHeader>
            <CardTitle>Order summary</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            {cart.totals ? (
              <>
                <CouponBox totals={cart.totals} onApply={cart.applyCoupon} onRemove={cart.removeCoupon} />
                <TotalsList totals={cart.totals} totalLabel="Estimated total" />
              </>
            ) : (
              <div className="space-y-3">
                <div className="flex justify-between"><span>Subtotal</span><span className="tabular-nums">{formatINR(cart.subtotal)}</span></div>
                {cart.savings > 0 && (
                  <div className="flex justify-between text-emerald-700 dark:text-emerald-400"><span>Savings on MRP</span><span className="tabular-nums">−{formatINR(cart.savings)}</span></div>
                )}
                <div className="flex justify-between"><span>Shipping</span><span className="tabular-nums">{shipping === 0 ? "Free" : formatINR(shipping)}</span></div>
                <Separator />
                <div className="flex justify-between text-base font-semibold">
                  <span>Estimated total</span>
                  <span className="tabular-nums">{formatINR(cart.subtotal + shipping)}</span>
                </div>
                <p className="text-xs text-muted-foreground">Prices include GST. Log in to apply coupons.</p>
              </div>
            )}
            {shipping > 0 && threshold > 0 && goods < threshold && (
              <p className="text-xs text-muted-foreground">Add {formatINR(threshold - goods)} more for free delivery.</p>
            )}
            {cart.requiresPrescription && (
              <p className="flex gap-2 rounded-lg bg-primary/5 p-3 text-xs text-muted-foreground">
                <FileText className="size-4 shrink-0 text-primary" aria-hidden />
                Your cart has prescription lenses. Our optometrists verify your prescription before the order ships.
              </p>
            )}
            <Button asChild size="lg" className="h-11 w-full">
              <Link href={cart.isServer ? "/checkout" : "/login?next=/checkout"}>
                {cart.isServer ? "Proceed to checkout" : "Log in to check out"}
              </Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
