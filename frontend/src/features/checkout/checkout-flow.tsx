"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Loader2, MapPin, Plus, ShoppingBag, Truck, Wallet } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/common/empty-state";
import { ProductImage } from "@/components/common/product-image";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { AddressForm, formatAddressLines } from "@/features/account/address-form";
import { useAddresses } from "@/features/account/use-addresses";
import { CouponBox } from "@/features/cart/coupon-box";
import { useCart } from "@/hooks/use-cart";
import { deliveryEstimate, describeParams, formatDate, formatINR } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Address, CheckoutSummary, OrderDetail } from "@/types/commerce";

import { TotalsList } from "./totals-list";

const RX_LATER = "later";

function Step({ n, title, icon: Icon, children }: { n: number; title: string; icon: typeof MapPin; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-3 text-base">
          <span className="grid size-7 place-items-center rounded-full bg-primary text-xs text-primary-foreground">{n}</span>
          <Icon className="size-4 text-muted-foreground" aria-hidden />
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function Option({ value, selected, disabled, children }: { value: string; selected: boolean; disabled?: boolean; children: React.ReactNode }) {
  return (
    <Label
      htmlFor={`opt-${value}`}
      className={cn(
        "flex cursor-pointer items-start gap-3 rounded-lg border p-3 font-normal transition-colors",
        selected && "border-primary bg-primary/5",
        disabled && "cursor-not-allowed opacity-60",
      )}
    >
      <RadioGroupItem id={`opt-${value}`} value={value} disabled={disabled} className="mt-0.5" />
      <div className="min-w-0 flex-1 space-y-0.5 text-sm">{children}</div>
    </Label>
  );
}

export function CheckoutFlow() {
  const router = useRouter();
  const qc = useQueryClient();
  const cart = useCart();
  const addresses = useAddresses();
  const [addressId, setAddressId] = useState<string | null>(null);
  const [addingAddress, setAddingAddress] = useState(false);
  const [rxChoice, setRxChoice] = useState<string>(RX_LATER);
  const [notes, setNotes] = useState("");
  const [placing, setPlacing] = useState(false);
  // one key per checkout attempt: retries and double clicks return the same order
  const [idempotencyKey] = useState(() => crypto.randomUUID());

  const list = addresses.data ?? [];
  const shippingId = addressId ?? list.find((a) => a.is_default)?.id ?? list[0]?.id ?? null;
  const rx = rxChoice === RX_LATER ? null : rxChoice;
  const cartKey = `${cart.count}:${cart.totals?.grand_total ?? 0}:${cart.totals?.coupon ?? ""}`;

  const summary = useQuery({
    queryKey: queryKeys.checkoutSummary(shippingId, "COD", rx, cartKey),
    queryFn: async () =>
      (await api.post<CheckoutSummary>(endpoints.checkout.summary, { shipping_address: shippingId, payment_method: "COD", prescription: rx })).data,
    enabled: cart.isServer && cart.count > 0,
    placeholderData: (prev) => prev,
  });

  if (cart.isLoading || addresses.isLoading) {
    return (
      <div className="container-page grid gap-6 py-8 lg:grid-cols-[1fr_400px]">
        <Skeleton className="h-96" />
        <Skeleton className="h-96" />
      </div>
    );
  }

  if (cart.count === 0) {
    return (
      <div className="container-page py-12">
        <EmptyState
          icon={ShoppingBag}
          title="Your cart is empty"
          description="Add lenses to your cart to check out."
          action={<Button asChild><Link href="/products">Shop lenses</Link></Button>}
        />
      </div>
    );
  }

  const s = summary.data;
  const cod = s?.payment_methods.find((m) => m.id === "COD");
  const needsAddress = list.length === 0 || addingAddress;
  const canPlace = !!shippingId && !!s && !!cod?.available && !placing && !summary.isFetching;

  const placeOrder = async () => {
    if (!shippingId) return;
    setPlacing(true);
    try {
      const { data } = await api.post<OrderDetail>(endpoints.checkout.placeOrder, {
        shipping_address: shippingId,
        payment_method: "COD",
        prescription: rx,
        customer_notes: notes.trim() || undefined,
        idempotency_key: idempotencyKey,
      });
      qc.removeQueries({ queryKey: queryKeys.cart });
      qc.invalidateQueries({ queryKey: ["orders"] });
      qc.invalidateQueries({ queryKey: queryKeys.me });
      router.replace(`/account/orders/${data.id}?placed=1`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "We couldn't place your order. Please try again.");
      qc.invalidateQueries({ queryKey: queryKeys.cart });
      setPlacing(false);
    }
  };

  const onAddressSaved = (a: Address) => {
    qc.invalidateQueries({ queryKey: queryKeys.addresses });
    setAddressId(a.id);
    setAddingAddress(false);
  };

  return (
    <div className="container-page py-8">
      <h1 className="mb-6 text-3xl font-semibold tracking-tight">Checkout</h1>
      <div className="grid gap-8 lg:grid-cols-[1fr_400px]">
        <div className="space-y-6">
          <Step n={1} title="Delivery address" icon={MapPin}>
            {needsAddress ? (
              <AddressForm onSaved={onAddressSaved} onCancel={list.length ? () => setAddingAddress(false) : undefined} />
            ) : (
              <div className="space-y-3">
                <RadioGroup value={shippingId ?? ""} onValueChange={setAddressId}>
                  {list
                    .filter((a) => a.address_type !== "Billing")
                    .map((a) => (
                      <Option key={a.id} value={a.id} selected={a.id === shippingId}>
                        <p className="flex items-center gap-2 font-medium">
                          {a.full_name} <Badge variant="secondary">{a.label}</Badge>
                        </p>
                        <p className="text-muted-foreground">{formatAddressLines(a).join(" · ")}</p>
                      </Option>
                    ))}
                </RadioGroup>
                <Button variant="outline" size="sm" onClick={() => setAddingAddress(true)}><Plus /> Add a new address</Button>
                {s?.eta_days != null && (
                  <p className="flex items-center gap-2 text-sm text-emerald-700 dark:text-emerald-400">
                    <Truck className="size-4" aria-hidden /> {deliveryEstimate(s.eta_days)}
                  </p>
                )}
              </div>
            )}
          </Step>

          {s?.prescription.required && (
            <Step n={2} title="Prescription" icon={FileText}>
              <p className="mb-3 text-sm text-muted-foreground">
                Contact lenses need a valid prescription. Our optometrists check it before your order ships.
              </p>
              <RadioGroup value={rxChoice} onValueChange={setRxChoice}>
                {s.prescription.options.map((o) => (
                  <Option key={o.name} value={o.name} selected={rxChoice === o.name}>
                    <p className="font-medium">{o.patient_name}</p>
                    <p className="text-muted-foreground">
                      Prescribed {formatDate(o.prescription_date)}
                      {o.expiry_date ? ` · valid till ${formatDate(o.expiry_date)}` : ""} ·{" "}
                      {o.status === "Approved" ? "Verified" : "Awaiting verification"}
                    </p>
                  </Option>
                ))}
                <Option value={RX_LATER} selected={rxChoice === RX_LATER}>
                  <p className="font-medium">Upload after placing the order</p>
                  <p className="text-muted-foreground">
                    We&apos;ll hold your lenses and ask for the prescription on the order page.
                  </p>
                </Option>
              </RadioGroup>
              <Button asChild variant="outline" size="sm" className="mt-3">
                <Link href="/account/prescriptions/new?next=/checkout"><Plus /> Upload a new prescription</Link>
              </Button>
            </Step>
          )}

          <Step n={s?.prescription.required ? 3 : 2} title="Payment" icon={Wallet}>
            <RadioGroup value="COD">
              <Option value="COD" selected={!!cod?.available} disabled={!cod?.available}>
                <p className="font-medium">Cash on delivery{cod?.charge ? ` (+${formatINR(cod.charge)})` : ""}</p>
                <p className="text-muted-foreground">
                  {cod?.available ? "Pay in cash or UPI when your order arrives." : (cod?.reason ?? "Checking availability…")}
                </p>
              </Option>
            </RadioGroup>
            <p className="mt-3 text-xs text-muted-foreground">Online payments (UPI, cards) are coming soon.</p>
            <div className="mt-4 grid gap-1.5">
              <Label htmlFor="notes">Delivery instructions (optional)</Label>
              <Textarea id="notes" value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} rows={2} />
            </div>
          </Step>
        </div>

        <Card className="h-fit lg:sticky lg:top-36">
          <CardHeader>
            <CardTitle>Order summary</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <ul className="max-h-72 space-y-3 overflow-y-auto">
              {cart.lines.map((l) => (
                <li key={l.id} className="flex gap-3 text-sm">
                  <ProductImage src={l.image} alt={l.productName} className="size-12 shrink-0 rounded-md border" sizes="48px" />
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-1 font-medium">{l.productName}</p>
                    <p className="text-xs text-muted-foreground">
                      {l.eye !== "N/A" && `${l.eye} · `}
                      {describeParams(l)} · Qty {l.qty}
                    </p>
                  </div>
                  <span className="tabular-nums">{formatINR(l.unitPrice * l.qty)}</span>
                </li>
              ))}
            </ul>
            <CouponBox
              totals={s?.totals ?? cart.totals}
              onApply={cart.applyCoupon}
              onRemove={cart.removeCoupon}
            />
            {s ? <TotalsList totals={s.totals} /> : <Skeleton className="h-32" />}
            {summary.error && (
              <p role="alert" className="text-sm text-destructive">
                {summary.error instanceof ApiError ? summary.error.message : "Couldn't load the order summary"}
              </p>
            )}
            <Button size="lg" className="h-11 w-full" disabled={!canPlace} onClick={placeOrder}>
              {placing && <Loader2 className="animate-spin" />}
              Place order{s ? ` · ${formatINR(s.totals.grand_total)}` : ""}
            </Button>
            <p className="text-xs text-muted-foreground">
              By placing the order you agree to our terms and <Link href="/privacy" className="underline">privacy policy</Link>.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
