"use client";

import { Loader2, TicketPercent, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/services/frappe-client";
import type { CartTotals, ServerCart } from "@/types/commerce";

type Props = {
  totals: CartTotals | null;
  onApply: (code: string) => Promise<ServerCart>;
  onRemove: () => void;
};

export function CouponBox({ totals, onApply, onRemove }: Props) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  if (totals?.coupon) {
    return (
      <div className="flex items-center justify-between rounded-lg border border-dashed border-emerald-600/50 bg-emerald-50 px-3 py-2 text-sm dark:bg-emerald-950/40">
        <span className="flex items-center gap-2 font-medium text-emerald-800 dark:text-emerald-300">
          <TicketPercent className="size-4" aria-hidden /> {totals.coupon} applied
        </span>
        <Button variant="ghost" size="icon-xs" aria-label="Remove coupon" onClick={onRemove}>
          <X />
        </Button>
      </div>
    );
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!code.trim()) return;
    setPending(true);
    setError(null);
    try {
      await onApply(code.trim());
      toast.success("Coupon applied");
      setCode("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Couldn't apply this coupon");
    } finally {
      setPending(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-1.5" noValidate>
      <div className="flex gap-2">
        <Input
          value={code}
          onChange={(e) => setCode(e.target.value.toUpperCase())}
          placeholder="Coupon code"
          aria-label="Coupon code"
          aria-invalid={!!error}
          maxLength={20}
          autoCapitalize="characters"
        />
        <Button type="submit" variant="outline" disabled={pending || !code.trim()}>
          {pending ? <Loader2 className="animate-spin" /> : "Apply"}
        </Button>
      </div>
      {(error || totals?.coupon_error) && (
        <p role="alert" className="text-xs text-destructive">{error ?? totals?.coupon_error}</p>
      )}
    </form>
  );
}
