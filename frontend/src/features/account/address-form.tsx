"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { INDIAN_STATES } from "@/lib/constants";
import { mobileSchema, pincodeSchema } from "@/lib/validators";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Address } from "@/types/commerce";

const optional = z.string().trim().max(140).optional().or(z.literal(""));

const schema = z.object({
  label: z.enum(["Home", "Work", "Other"]),
  full_name: z.string().trim().min(2, "Enter the recipient's name").max(140),
  phone: mobileSchema,
  address_line1: z.string().trim().min(3, "Enter house / flat and street").max(140),
  address_line2: optional,
  landmark: optional,
  city: z.string().trim().min(2, "Enter the city").max(80),
  state: z.enum(INDIAN_STATES, { message: "Choose a state" }),
  pincode: pincodeSchema,
  gstin: z
    .string()
    .trim()
    .toUpperCase()
    .regex(/^$|^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/, "Enter a valid GSTIN")
    .optional(),
});

type Values = z.input<typeof schema>;

function FieldError({ message }: { message?: string }) {
  return message ? <p className="text-xs text-destructive">{message}</p> : null;
}

type Props = { address?: Address; onSaved: (address: Address) => void; onCancel?: () => void };

export function AddressForm({ address, onSaved, onCancel }: Props) {
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      label: address?.label ?? "Home",
      full_name: address?.full_name ?? "",
      phone: address?.phone ?? "",
      address_line1: address?.address_line1 ?? "",
      address_line2: address?.address_line2 ?? "",
      landmark: address?.landmark ?? "",
      city: address?.city ?? "",
      state: (address?.state as Values["state"]) ?? undefined,
      pincode: address?.pincode ?? "",
      gstin: address?.gstin ?? "",
    },
  });
  const errors = form.formState.errors;

  const onSubmit = form.handleSubmit(async (raw) => {
    setError(null);
    const values = schema.parse(raw);
    try {
      const { data } = address
        ? await api.post<Address>(endpoints.account.updateAddress, { address: address.id, ...values })
        : await api.post<Address>(endpoints.account.addAddress, values);
      onSaved(data);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't save the address");
    }
  });

  const field = (name: keyof Values, label: string, props: React.ComponentProps<typeof Input> = {}) => (
    <div className="grid gap-1.5">
      <Label htmlFor={`addr-${name}`}>{label}</Label>
      <Input id={`addr-${name}`} aria-invalid={!!errors[name]} {...form.register(name)} {...props} />
      <FieldError message={errors[name]?.message} />
    </div>
  );

  return (
    <form onSubmit={onSubmit} className="grid gap-4" noValidate>
      {error && <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        {field("full_name", "Full name", { autoComplete: "name" })}
        {field("phone", "Mobile number", { autoComplete: "tel-national", inputMode: "numeric" })}
      </div>
      {field("address_line1", "Flat / house no., street", { autoComplete: "address-line1" })}
      <div className="grid gap-4 sm:grid-cols-2">
        {field("address_line2", "Area, locality (optional)", { autoComplete: "address-line2" })}
        {field("landmark", "Landmark (optional)")}
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        {field("pincode", "Pincode", { autoComplete: "postal-code", inputMode: "numeric", maxLength: 6 })}
        {field("city", "City", { autoComplete: "address-level2" })}
        <div className="grid gap-1.5">
          <Label htmlFor="addr-state">State</Label>
          <Controller
            control={form.control}
            name="state"
            render={({ field: f }) => (
              <Select value={f.value} onValueChange={f.onChange}>
                <SelectTrigger id="addr-state" className="w-full" aria-invalid={!!errors.state}>
                  <SelectValue placeholder="Choose" />
                </SelectTrigger>
                <SelectContent>
                  {INDIAN_STATES.map((s) => (
                    <SelectItem key={s} value={s}>{s}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
          <FieldError message={errors.state?.message} />
        </div>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor="addr-label">Save as</Label>
          <Controller
            control={form.control}
            name="label"
            render={({ field: f }) => (
              <Select value={f.value} onValueChange={f.onChange}>
                <SelectTrigger id="addr-label" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {(["Home", "Work", "Other"] as const).map((l) => (
                    <SelectItem key={l} value={l}>{l}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
          />
        </div>
        {field("gstin", "GSTIN for business invoice (optional)", { autoCapitalize: "characters", maxLength: 15 })}
      </div>
      <div className="flex gap-2">
        <Button type="submit" disabled={form.formState.isSubmitting}>
          {form.formState.isSubmitting && <Loader2 className="animate-spin" />} Save address
        </Button>
        {onCancel && (
          <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
        )}
      </div>
    </form>
  );
}

export function formatAddressLines(a: Address): string[] {
  return [
    a.address_line1,
    [a.address_line2, a.landmark && `Landmark: ${a.landmark}`].filter(Boolean).join(", "),
    `${a.city}, ${a.state} ${a.pincode}`,
    `+91 ${a.phone}`,
  ].filter(Boolean);
}
