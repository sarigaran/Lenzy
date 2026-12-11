"use client";

import { ShoppingBag } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { CartLineItem } from "@/features/cart/cart-line-item";
import { useCart } from "@/hooks/use-cart";
import { formatINR } from "@/lib/format";

export function CartDrawer({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { lines, subtotal, savings, count, updateQty, remove, isMutating } = useCart();

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="flex w-full flex-col sm:max-w-md">
        <SheetHeader>
          <SheetTitle>Your cart ({count})</SheetTitle>
        </SheetHeader>
        {lines.length === 0 ? (
          <div className="px-4">
            <EmptyState
              icon={ShoppingBag}
              title="Your cart is empty"
              description="Find your lenses by brand, type or power."
              action={
                <Button asChild onClick={() => onOpenChange(false)}>
                  <Link href="/products">Shop lenses</Link>
                </Button>
              }
            />
          </div>
        ) : (
          <>
            <div className="flex-1 divide-y overflow-y-auto px-4">
              {lines.map((line) => (
                <CartLineItem key={line.id} line={line} compact disabled={isMutating} onQtyChange={updateQty} onRemove={remove} />
              ))}
            </div>
            <SheetFooter className="border-t">
              <div className="flex justify-between text-sm">
                <span>Subtotal</span>
                <span className="font-semibold tabular-nums">{formatINR(subtotal)}</span>
              </div>
              {savings > 0 && (
                <p className="text-sm text-emerald-700 dark:text-emerald-400">You save {formatINR(savings)} on MRP</p>
              )}
              <Button asChild size="lg" className="w-full" onClick={() => onOpenChange(false)}>
                <Link href="/cart">View cart</Link>
              </Button>
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
