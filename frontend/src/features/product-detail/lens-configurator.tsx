"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, FileText, Loader2, Minus, Plus, ShoppingBag, XCircle } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useCart } from "@/hooks/use-cart";
import { deliveryEstimate, formatINR } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { CartEye } from "@/stores/guest-cart-store";
import { useUi } from "@/stores/ui-store";
import type { LensParams, ProductDetail, VariantOffer } from "@/types/catalog";

type EyeKey = "right" | "left";
type EyeState = { enabled: boolean; qty: number; params: Partial<Record<keyof LensParams, string>> };

const PARAM_FIELDS: { key: keyof LensParams; label: string; optionKey: keyof ProductDetail["options"] }[] = [
  { key: "sph", label: "Power (SPH)", optionKey: "sph" },
  { key: "cyl", label: "Cylinder (CYL)", optionKey: "cyl" },
  { key: "axis", label: "Axis", optionKey: "axis" },
  { key: "add", label: "Addition (ADD)", optionKey: "add" },
  { key: "bc", label: "Base curve (BC)", optionKey: "base_curve" },
  { key: "dia", label: "Diameter (DIA)", optionKey: "diameter" },
  { key: "color", label: "Colour", optionKey: "color" },
];

type Choice = { value: string; label: string };

function choicesFor(product: ProductDetail, key: keyof LensParams): Choice[] {
  const o = product.options;
  switch (key) {
    case "sph":
      return o.sph.map((p) => ({ value: String(p.value), label: p.label }));
    case "cyl":
      return o.cyl.map((p) => ({ value: String(p.value), label: p.label }));
    case "add":
      return o.add.map((p) => ({ value: String(p.value), label: p.label }));
    case "axis":
      return o.axis.map((a) => ({ value: String(a), label: `${a}°` }));
    case "bc":
      return o.base_curve.map((v) => ({ value: String(v), label: v.toFixed(1) }));
    case "dia":
      return o.diameter.map((v) => ({ value: String(v), label: v.toFixed(1) }));
    case "color":
      return o.color.map((c) => ({ value: c, label: c }));
  }
}

function initialEye(fields: { key: keyof LensParams; choices: Choice[] }[]): EyeState {
  const params: EyeState["params"] = {};
  // single-option parameters (often BC/DIA) are preselected
  for (const f of fields) if (f.choices.length === 1) params[f.key] = f.choices[0].value;
  return { enabled: true, qty: 1, params };
}

function toLensParams(params: EyeState["params"]): LensParams {
  const out: LensParams = {};
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === "") continue;
    if (k === "color") out.color = v;
    else (out as Record<string, number>)[k] = Number(v);
  }
  return out;
}

function useOffer(slug: string, params: LensParams, enabled: boolean) {
  return useQuery({
    queryKey: queryKeys.variant(slug, params),
    queryFn: async () =>
      (await api.get<VariantOffer>(endpoints.catalog.resolveVariant, { slug, ...params } as Record<string, string | number>)).data,
    enabled,
    staleTime: 60_000,
    retry: false,
  });
}

function QtyStepper({ value, onChange, label }: { value: number; onChange: (v: number) => void; label: string }) {
  return (
    <div className="flex items-center gap-1" role="group" aria-label={label}>
      <Button type="button" variant="outline" size="icon-sm" onClick={() => onChange(Math.max(1, value - 1))} aria-label="Decrease quantity">
        <Minus />
      </Button>
      <span className="w-8 text-center tabular-nums" aria-live="polite">{value}</span>
      <Button type="button" variant="outline" size="icon-sm" onClick={() => onChange(Math.min(20, value + 1))} aria-label="Increase quantity">
        <Plus />
      </Button>
    </div>
  );
}

function OfferStatus({ query, complete }: { query: ReturnType<typeof useOffer>; complete: boolean }) {
  if (!complete) return <p className="text-xs text-muted-foreground">Choose all values to see availability</p>;
  if (query.isLoading) return <p className="flex items-center gap-1 text-xs text-muted-foreground"><Loader2 className="size-3 animate-spin" /> Checking availability…</p>;
  if (query.error) {
    const msg = query.error instanceof ApiError && query.error.status === 404 ? "This combination isn't made for this lens" : "Couldn't check availability";
    return <p className="flex items-center gap-1 text-xs text-destructive"><XCircle className="size-3.5" /> {msg}</p>;
  }
  if (!query.data) return null;
  return query.data.in_stock ? (
    <p className="flex items-center gap-1 text-xs text-emerald-700 dark:text-emerald-400">
      <CheckCircle2 className="size-3.5" /> In stock · {deliveryEstimate(query.data.eta_days)}
    </p>
  ) : (
    <p className="flex items-center gap-1 text-xs text-destructive"><XCircle className="size-3.5" /> Out of stock for this power</p>
  );
}

export function LensConfigurator({ product }: { product: ProductDetail }) {
  const cart = useCart();
  const [adding, setAdding] = useState(false);
  const setCartOpen = useUi((s) => s.setCartOpen);
  const isLens = product.product_type === "Contact Lens";

  const fields = useMemo(
    () =>
      PARAM_FIELDS.map((f) => ({ ...f, choices: choicesFor(product, f.key) })).filter((f) => f.choices.length > 0),
    [product],
  );

  const [eyes, setEyes] = useState<Record<EyeKey, EyeState>>(() => ({
    right: initialEye(fields),
    left: initialEye(fields),
  }));
  const [qtySingle, setQtySingle] = useState(1);

  const rightParams = toLensParams(eyes.right.params);
  const leftParams = toLensParams(eyes.left.params);
  const complete = (e: EyeState) => fields.every((f) => e.params[f.key]);
  const rightOffer = useOffer(product.slug, rightParams, isLens && eyes.right.enabled && complete(eyes.right));
  const leftOffer = useOffer(product.slug, leftParams, isLens && eyes.left.enabled && complete(eyes.left));
  const singleOffer = useOffer(product.slug, {}, !isLens);

  const setParam = (eye: EyeKey, key: keyof LensParams, value: string) =>
    setEyes((s) => ({ ...s, [eye]: { ...s[eye], params: { ...s[eye].params, [key]: value } } }));

  const copyRightToLeft = () => setEyes((s) => ({ ...s, left: { ...s.left, params: { ...s.right.params } } }));

  const activeEyes = (["right", "left"] as EyeKey[]).filter((k) => eyes[k].enabled);
  const offers = { right: rightOffer.data, left: leftOffer.data };
  const lensReady = activeEyes.length > 0 && activeEyes.every((k) => complete(eyes[k]) && offers[k]?.in_stock);
  const total = isLens
    ? activeEyes.reduce((sum, k) => sum + (offers[k]?.price ?? 0) * eyes[k].qty, 0)
    : (singleOffer.data?.price ?? 0) * qtySingle;

  const addToCart = async () => {
    const lineGroup = crypto.randomUUID();
    const image = product.images[0]?.url ?? null;
    const base = { lineGroup, productSlug: product.slug, productName: product.name, image, requiresPrescription: product.requires_prescription };
    let ok: boolean;
    setAdding(true);
    if (!isLens) {
      const o = singleOffer.data;
      if (!o) return setAdding(false);
      ok = await cart.add({
        kind: "single",
        slug: product.slug,
        variant: o.variant,
        qty: qtySingle,
        guestLines: [{ ...base, variant: o.variant, sku: o.sku, eye: "N/A", params: {}, qty: qtySingle, unitPrice: o.price, mrp: o.mrp }],
      });
    } else {
      const eyeInput = (k: EyeKey) =>
        eyes[k].enabled ? { params: k === "right" ? rightParams : leftParams, qty: eyes[k].qty } : undefined;
      ok = await cart.add({
        kind: "lens",
        slug: product.slug,
        right: eyeInput("right"),
        left: eyeInput("left"),
        guestLines: activeEyes.map((k) => {
          const o = offers[k]!;
          return {
            ...base,
            variant: o.variant,
            sku: o.sku,
            eye: (k === "right" ? "Right" : "Left") as CartEye,
            params: k === "right" ? rightParams : leftParams,
            qty: eyes[k].qty,
            unitPrice: o.price,
            mrp: o.mrp,
          };
        }),
      });
    }
    setAdding(false);
    if (!ok) return;
    toast.success("Added to cart");
    setCartOpen(true);
  };

  if (!isLens) {
    return (
      <div className="space-y-4 rounded-xl border p-5">
        <div className="flex items-center justify-between">
          <span className="text-sm font-medium">Quantity</span>
          <QtyStepper value={qtySingle} onChange={setQtySingle} label="Quantity" />
        </div>
        <OfferStatus query={singleOffer} complete />
        <Button size="lg" className="h-11 w-full" disabled={adding || !singleOffer.data?.in_stock} onClick={addToCart}>
          <ShoppingBag /> Add to cart · {formatINR(total)}
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-5 rounded-xl border p-5">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">Choose your prescription</h2>
        <Button variant="link" size="sm" className="h-auto p-0" onClick={copyRightToLeft} disabled={!eyes.right.enabled || !eyes.left.enabled}>
          Same for both eyes
        </Button>
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        {(["right", "left"] as EyeKey[]).map((eye) => {
          const state = eyes[eye];
          const offerQuery = eye === "right" ? rightOffer : leftOffer;
          const label = eye === "right" ? "Right eye (OD)" : "Left eye (OS)";
          return (
            <fieldset key={eye} className={cn("space-y-3 rounded-lg bg-muted/40 p-4", !state.enabled && "opacity-60")}>
              <legend className="sr-only">{label}</legend>
              <div className="flex items-center gap-2">
                <Checkbox
                  id={`${eye}-enabled`}
                  checked={state.enabled}
                  onCheckedChange={(v) => setEyes((s) => ({ ...s, [eye]: { ...s[eye], enabled: v === true } }))}
                />
                <Label htmlFor={`${eye}-enabled`} className="font-medium">{label}</Label>
              </div>
              {fields.map((f) => (
                <div key={f.key} className="grid gap-1">
                  <Label htmlFor={`${eye}-${f.key}`} className="text-xs text-muted-foreground">{f.label}</Label>
                  <Select
                    value={state.params[f.key] ?? ""}
                    onValueChange={(v) => setParam(eye, f.key, v)}
                    disabled={!state.enabled}
                  >
                    <SelectTrigger id={`${eye}-${f.key}`} className="w-full bg-background">
                      <SelectValue placeholder="Select" />
                    </SelectTrigger>
                    <SelectContent className="max-h-72">
                      {f.choices.map((c) => (
                        <SelectItem key={c.value} value={c.value}>{c.label}</SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              ))}
              <div className="flex items-center justify-between pt-1">
                <span className="text-xs text-muted-foreground">Boxes</span>
                <QtyStepper
                  value={state.qty}
                  onChange={(qty) => setEyes((s) => ({ ...s, [eye]: { ...s[eye], qty } }))}
                  label={`${label} boxes`}
                />
              </div>
              {state.enabled && (
                <>
                  <OfferStatus query={offerQuery} complete={complete(state)} />
                  {offerQuery.data && (
                    <p className="text-xs text-muted-foreground">{formatINR(offerQuery.data.price)} per box</p>
                  )}
                </>
              )}
            </fieldset>
          );
        })}
      </div>
      {product.requires_prescription && (
        <p className="flex gap-2 rounded-lg bg-primary/5 p-3 text-sm text-muted-foreground">
          <FileText className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden />
          You will be asked for a valid contact lens prescription at checkout. Our optometrists verify it before dispatch.
        </p>
      )}
      <Button size="lg" className="h-11 w-full" disabled={adding || !lensReady} onClick={addToCart}>
        <ShoppingBag /> {lensReady ? `Add to cart · ${formatINR(total)}` : "Select your power for each eye"}
      </Button>
    </div>
  );
}
