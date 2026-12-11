"use client";

import { Minus, Plus, Trash2 } from "lucide-react";
import Link from "next/link";

import { ProductImage } from "@/components/common/product-image";
import { Button } from "@/components/ui/button";
import { describeParams, formatINR } from "@/lib/format";
import type { CartLineView } from "@/types/commerce";

type Props = {
  line: CartLineView;
  compact?: boolean;
  disabled?: boolean;
  onQtyChange: (id: string, qty: number) => void;
  onRemove: (id: string) => void;
};

export function CartLineItem({ line, compact = false, disabled = false, onQtyChange, onRemove }: Props) {
  return (
    <div className="flex gap-3 py-4">
      <ProductImage src={line.image} alt={line.productName} className="size-20 shrink-0 rounded-lg border" sizes="80px" />
      <div className="min-w-0 flex-1 space-y-1">
        <Link href={`/products/${line.productSlug}`} className="line-clamp-2 text-sm font-medium hover:text-primary">
          {line.productName}
        </Link>
        {line.eye !== "N/A" && (
          <p className="text-xs font-medium text-primary">{line.eye === "Right" ? "Right eye (OD)" : "Left eye (OS)"}</p>
        )}
        <p className="text-xs text-muted-foreground">{describeParams(line)}</p>
        <div className="flex items-center justify-between pt-1">
          <div className="flex items-center gap-1" role="group" aria-label="Quantity">
            <Button variant="outline" size="icon-xs" aria-label="Decrease" onClick={() => onQtyChange(line.id, line.qty - 1)} disabled={disabled || line.qty <= 1}>
              <Minus />
            </Button>
            <span className="w-7 text-center text-sm tabular-nums">{line.qty}</span>
            <Button variant="outline" size="icon-xs" aria-label="Increase" onClick={() => onQtyChange(line.id, line.qty + 1)} disabled={disabled || line.qty >= 20}>
              <Plus />
            </Button>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold tabular-nums">{formatINR(line.unitPrice * line.qty)}</span>
            <Button variant="ghost" size={compact ? "icon-xs" : "icon-sm"} aria-label="Remove" disabled={disabled} onClick={() => onRemove(line.id)}>
              <Trash2 />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
