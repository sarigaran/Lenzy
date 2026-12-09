"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { notifyAuthChanged } from "@/hooks/use-auth";
import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import type { Profile } from "@/types/account";

import { FieldError } from "./auth-card";

const schema = z.object({
  usr: z.string().trim().min(3, "Enter your email or mobile number"),
  pwd: z.string().min(1, "Enter your password"),
});

/** Only allow relative, same-site redirects after login. */
export function safeNext(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/account";
}

export function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { usr: "", pwd: "" } });

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const { data } = await api.auth<Profile>("login", values);
      qc.setQueryData(queryKeys.me, data);
      notifyAuthChanged();
      router.replace(safeNext(searchParams.get("next")));
      router.refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Login failed");
    }
  });

  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {error && (
        <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">
          {error}
        </p>
      )}
      <div className="grid gap-1.5">
        <Label htmlFor="usr">Email or mobile number</Label>
        <Input id="usr" autoComplete="username" {...form.register("usr")} aria-invalid={!!form.formState.errors.usr} />
        <FieldError message={form.formState.errors.usr?.message} />
      </div>
      <div className="grid gap-1.5">
        <div className="flex items-center justify-between">
          <Label htmlFor="pwd">Password</Label>
          <Link href="/forgot-password" className="text-xs text-primary hover:underline">
            Forgot password?
          </Link>
        </div>
        <Input id="pwd" type="password" autoComplete="current-password" {...form.register("pwd")} aria-invalid={!!form.formState.errors.pwd} />
        <FieldError message={form.formState.errors.pwd?.message} />
      </div>
      <Button type="submit" size="lg" className="h-10 w-full" disabled={form.formState.isSubmitting}>
        {form.formState.isSubmitting ? "Signing in…" : "Log in"}
      </Button>
      <p className="text-center text-sm text-muted-foreground">
        New here?{" "}
        <Link href={`/register${searchParams.get("next") ? `?next=${encodeURIComponent(searchParams.get("next")!)}` : ""}`} className="text-primary hover:underline">
          Create an account
        </Link>
      </p>
    </form>
  );
}
