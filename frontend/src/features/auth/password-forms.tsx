"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2, MailCheck } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { emailSchema, passwordSchema } from "@/lib/validators";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";

import { FieldError } from "./auth-card";

function ErrorBanner({ error }: { error: string | null }) {
  if (!error) return null;
  return <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</p>;
}

export function ForgotPasswordForm() {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<{ email: string }>({ resolver: zodResolver(z.object({ email: emailSchema })), defaultValues: { email: "" } });
  if (sent) {
    return (
      <div className="space-y-3 text-center">
        <MailCheck className="mx-auto size-10 text-primary" />
        <p className="text-sm text-muted-foreground">If an account exists for this email, we have sent a link to reset your password.</p>
        <Button asChild variant="outline"><Link href="/login">Back to log in</Link></Button>
      </div>
    );
  }
  return (
    <form
      className="space-y-4"
      noValidate
      onSubmit={form.handleSubmit(async (v) => {
        setError(null);
        try {
          await api.post(endpoints.auth.forgotPassword, v);
          setSent(true);
        } catch (e) {
          setError(e instanceof Error ? e.message : "Something went wrong");
        }
      })}
    >
      <ErrorBanner error={error} />
      <div className="grid gap-1.5">
        <Label htmlFor="email">Email</Label>
        <Input id="email" type="email" autoComplete="email" {...form.register("email")} />
        <FieldError message={form.formState.errors.email?.message} />
      </div>
      <Button type="submit" className="h-10 w-full" disabled={form.formState.isSubmitting}>Send reset link</Button>
    </form>
  );
}

const resetSchema = z
  .object({ password: passwordSchema, confirm: z.string() })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });

export function ResetPasswordForm() {
  const key = useSearchParams().get("key") ?? "";
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<z.infer<typeof resetSchema>>({ resolver: zodResolver(resetSchema), defaultValues: { password: "", confirm: "" } });
  if (!key) return <ErrorBanner error="This reset link is incomplete. Request a new one." />;
  if (done) {
    return (
      <div className="space-y-3 text-center">
        <CheckCircle2 className="mx-auto size-10 text-emerald-600" />
        <p className="text-sm text-muted-foreground">Your password has been changed. Please log in with your new password.</p>
        <Button asChild><Link href="/login">Log in</Link></Button>
      </div>
    );
  }
  return (
    <form
      className="space-y-4"
      noValidate
      onSubmit={form.handleSubmit(async (v) => {
        setError(null);
        try {
          await api.post(endpoints.auth.resetPassword, { key, new_password: v.password });
          setDone(true);
        } catch (e) {
          setError(e instanceof Error ? e.message : "Something went wrong");
        }
      })}
    >
      <ErrorBanner error={error} />
      <div className="grid gap-1.5">
        <Label htmlFor="password">New password</Label>
        <Input id="password" type="password" autoComplete="new-password" {...form.register("password")} />
        <FieldError message={form.formState.errors.password?.message} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="confirm">Confirm new password</Label>
        <Input id="confirm" type="password" autoComplete="new-password" {...form.register("confirm")} />
        <FieldError message={form.formState.errors.confirm?.message} />
      </div>
      <Button type="submit" className="h-10 w-full" disabled={form.formState.isSubmitting}>Set new password</Button>
    </form>
  );
}

export function ChangePasswordForm() {
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const schema = z
    .object({ old_password: z.string().min(1, "Enter your current password"), password: passwordSchema, confirm: z.string() })
    .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema), defaultValues: { old_password: "", password: "", confirm: "" } });
  return (
    <form
      className="max-w-md space-y-4"
      noValidate
      onSubmit={form.handleSubmit(async (v) => {
        setError(null);
        setDone(false);
        try {
          await api.post(endpoints.auth.changePassword, { old_password: v.old_password, new_password: v.password });
          setDone(true);
          form.reset();
        } catch (e) {
          setError(e instanceof Error ? e.message : "Something went wrong");
        }
      })}
    >
      <ErrorBanner error={error} />
      {done && <p className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300">Password updated. Other devices have been signed out.</p>}
      <div className="grid gap-1.5">
        <Label htmlFor="old_password">Current password</Label>
        <Input id="old_password" type="password" autoComplete="current-password" {...form.register("old_password")} />
        <FieldError message={form.formState.errors.old_password?.message} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="new_password">New password</Label>
        <Input id="new_password" type="password" autoComplete="new-password" {...form.register("password")} />
        <FieldError message={form.formState.errors.password?.message} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="confirm_password">Confirm new password</Label>
        <Input id="confirm_password" type="password" autoComplete="new-password" {...form.register("confirm")} />
        <FieldError message={form.formState.errors.confirm?.message} />
      </div>
      <Button type="submit" disabled={form.formState.isSubmitting}>Update password</Button>
    </form>
  );
}

export function VerifyEmail() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"idle" | "loading" | "done" | "error">("idle");
  const [message, setMessage] = useState("");
  if (!token) return <ErrorBanner error="This verification link is incomplete." />;
  if (state === "done") {
    return (
      <div className="space-y-3 text-center">
        <CheckCircle2 className="mx-auto size-10 text-emerald-600" />
        <p className="text-sm text-muted-foreground">Your email address is verified. Thank you!</p>
        <Button asChild><Link href="/products">Continue shopping</Link></Button>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      {state === "error" && <ErrorBanner error={message} />}
      <p className="text-sm text-muted-foreground">Confirm that this email address belongs to you.</p>
      <Button
        className="w-full"
        disabled={state === "loading"}
        onClick={async () => {
          setState("loading");
          try {
            await api.post(endpoints.auth.verifyEmail, { token });
            setState("done");
          } catch (e) {
            setMessage(e instanceof Error ? e.message : "Verification failed");
            setState("error");
          }
        }}
      >
        Verify my email
      </Button>
    </div>
  );
}
