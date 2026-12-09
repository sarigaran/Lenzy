"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { notifyAuthChanged } from "@/hooks/use-auth";
import { queryKeys } from "@/lib/query-keys";
import { emailSchema, isAdult, mobileSchema, passwordSchema } from "@/lib/validators";
import { api } from "@/services/frappe-client";
import type { Profile } from "@/types/account";

import { FieldError } from "./auth-card";
import { safeNext } from "./login-form";

const schema = z
  .object({
    full_name: z.string().trim().min(2, "Enter your full name").max(140),
    email: emailSchema,
    mobile: mobileSchema,
    date_of_birth: z.string().refine((v) => isAdult(v), "You must be 18 or older to register"),
    password: passwordSchema,
    confirm: z.string(),
    privacy_consent: z.literal(true, { error: "Please accept the privacy policy" }),
    marketing_consent: z.boolean(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });

type FormInput = z.input<typeof schema>;
type FormOutput = z.output<typeof schema>;

export function RegisterForm({ privacyPolicyVersion }: { privacyPolicyVersion: string }) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<FormInput, unknown, FormOutput>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", email: "", mobile: "", date_of_birth: "", password: "", confirm: "", marketing_consent: false },
  });
  const { errors } = form.formState;

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const { data } = await api.auth<Profile>("register", {
        full_name: values.full_name,
        email: values.email,
        mobile: values.mobile,
        password: values.password,
        date_of_birth: values.date_of_birth,
        privacy_consent: 1,
        privacy_policy_version: privacyPolicyVersion,
        marketing_consent: values.marketing_consent ? 1 : 0,
      });
      qc.setQueryData(queryKeys.me, data);
      notifyAuthChanged();
      toast.success("Account created. Check your email to verify your address.");
      router.replace(safeNext(searchParams.get("next")));
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Registration failed");
    }
  });

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {error && <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      <div className="grid gap-1.5">
        <Label htmlFor="full_name">Full name</Label>
        <Input id="full_name" autoComplete="name" {...form.register("full_name")} aria-invalid={!!errors.full_name} />
        <FieldError message={errors.full_name?.message} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor="email">Email</Label>
          <Input id="email" type="email" autoComplete="email" {...form.register("email")} aria-invalid={!!errors.email} />
          <FieldError message={errors.email?.message} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="mobile">Mobile</Label>
          <Input id="mobile" type="tel" inputMode="numeric" autoComplete="tel-national" placeholder="98765 43210" {...form.register("mobile")} aria-invalid={!!errors.mobile} />
          <FieldError message={errors.mobile?.message} />
        </div>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="dob">Date of birth</Label>
        <Input id="dob" type="date" autoComplete="bday" {...form.register("date_of_birth")} aria-invalid={!!errors.date_of_birth} />
        <FieldError message={errors.date_of_birth?.message} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor="password">Password</Label>
          <Input id="password" type="password" autoComplete="new-password" {...form.register("password")} aria-invalid={!!errors.password} />
          <FieldError message={errors.password?.message} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="confirm">Confirm password</Label>
          <Input id="confirm" type="password" autoComplete="new-password" {...form.register("confirm")} aria-invalid={!!errors.confirm} />
          <FieldError message={errors.confirm?.message} />
        </div>
      </div>
      <p className="text-xs text-muted-foreground">Use 10+ characters with letters and numbers. Avoid common words or your name.</p>
      <div className="space-y-3 rounded-lg bg-muted/40 p-3">
        <Controller
          control={form.control}
          name="privacy_consent"
          render={({ field }) => (
            <div className="flex items-start gap-2">
              <Checkbox id="privacy" checked={field.value === true} onCheckedChange={(v) => field.onChange(v === true)} className="mt-0.5" />
              <Label htmlFor="privacy" className="text-sm font-normal leading-snug">
                I agree to the processing of my personal and health data (prescriptions) to fulfil my orders, as described in the{" "}
                <Link href="/privacy" className="text-primary underline">privacy policy</Link>.
              </Label>
            </div>
          )}
        />
        <FieldError message={errors.privacy_consent?.message} />
        <Controller
          control={form.control}
          name="marketing_consent"
          render={({ field }) => (
            <div className="flex items-start gap-2">
              <Checkbox id="marketing" checked={field.value} onCheckedChange={(v) => field.onChange(v === true)} className="mt-0.5" />
              <Label htmlFor="marketing" className="text-sm font-normal leading-snug">
                Send me offers and reminders by email or SMS (optional).
              </Label>
            </div>
          )}
        />
      </div>
      <Button type="submit" size="lg" className="h-10 w-full" disabled={form.formState.isSubmitting}>
        {form.formState.isSubmitting ? "Creating account…" : "Create account"}
      </Button>
      <p className="text-center text-sm text-muted-foreground">
        Already have an account? <Link href="/login" className="text-primary hover:underline">Log in</Link>
      </p>
    </form>
  );
}
