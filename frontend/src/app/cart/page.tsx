"use client";

import { useQuery } from "@tanstack/react-query";
import { FileText, ShoppingBag } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Separator } from "@/components/ui/separator";
import { CartLineItem } from "@/features/cart/cart-line-item";
import { useHydrated } from "@/hooks/use-hydrated";
import { formatINR } from "@/lib/format";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import { cartTotals, useGuestCart } from "@/stores/guest-cart-store";
import type { StoreInfo } from "@/types/account";

export default function CartPage() {
  const lines = useGuestCart((s) => s.lines);
  const hydrated = useHydrated();
  const { data: info } = useQuery({
    queryKey: ["store-info"],
    queryFn: async () => (await api.get<StoreInfo>(endpoints.content.storeInfo)).data,
    staleTime: 10 * 60_000,
  });

  if (!hydrated) return <div className="container-page py-16" aria-busy="true" />;

  const { subtotal, savings, count } = cartTotals(lines);
  const threshold = info?.shipping.free_shipping_threshold ?? 0;
  const shipping = subtotal >= threshold ? 0 : (info?.shipping.default_shipping_charge ?? 0);
  const needsRx = lines.some((l) => l.requiresPrescription);

  if (lines.length === 0) {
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

  return (
    <div className="container-page py-8">
      <h1 className="mb-6 text-3xl font-semibold tracking-tight">Cart ({count})</h1>
      <div className="grid gap-8 lg:grid-cols-[1fr_380px]">
        <div className="divide-y rounded-xl border px-4">
          {lines.map((line) => (
            <CartLineItem key={line.id} line={line} />
          ))}
        </div>
        <Card className="h-fit lg:sticky lg:top-36">
          <CardHeader>
            <CardTitle>Order summary</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div className="flex justify-between"><span>Subtotal</span><span className="tabular-nums">{formatINR(subtotal)}</span></div>
            {savings > 0 && (
              <div className="flex justify-between text-emerald-700 dark:text-emerald-400"><span>Savings on MRP</span><span className="tabular-nums">−{formatINR(savings)}</span></div>
            )}
            <div className="flex justify-between">
              <span>Shipping</span>
              <span className="tabular-nums">{shipping === 0 ? "Free" : formatINR(shipping)}</span>
            </div>
            {shipping > 0 && threshold > 0 && (
              <p className="text-xs text-muted-foreground">Add {formatINR(threshold - subtotal)} more for free delivery.</p>
            )}
            <Separator />
            <div className="flex justify-between text-base font-semibold">
              <span>Estimated total</span>
              <span className="tabular-nums">{formatINR(subtotal + shipping)}</span>
            </div>
            <p className="text-xs text-muted-foreground">Prices include GST. Final amount is confirmed at checkout.</p>
            {needsRx && (
              <p className="flex gap-2 rounded-lg bg-primary/5 p-3 text-xs text-muted-foreground">
                <FileText className="size-4 shrink-0 text-primary" aria-hidden />
                Your cart has prescription lenses. Keep your contact lens prescription ready for checkout.
              </p>
            )}
            <Button asChild size="lg" className="h-11 w-full">
              <Link href="/checkout">Proceed to checkout</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
