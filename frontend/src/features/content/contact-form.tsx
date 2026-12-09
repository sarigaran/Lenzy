"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { FieldError } from "@/features/auth/auth-card";
import { emailSchema } from "@/lib/validators";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";

const CATEGORIES = ["General", "Order", "Product Complaint", "Adverse Event", "Grievance"] as const;

const schema = z.object({
  full_name: z.string().trim().min(2, "Enter your name").max(140),
  email: emailSchema,
  mobile: z.string().trim().max(15).optional(),
  category: z.enum(CATEGORIES),
  subject: z.string().trim().min(3, "Add a subject").max(200),
  message: z.string().trim().min(10, "Tell us a little more").max(5000),
});

export function ContactForm() {
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const form = useForm<z.infer<typeof schema>>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", email: "", mobile: "", category: "General", subject: "", message: "" },
  });
  const { errors } = form.formState;

  if (done) {
    return (
      <div className="space-y-2 rounded-xl border p-6 text-center">
        <CheckCircle2 className="mx-auto size-10 text-emerald-600" />
        <p className="font-medium">Thanks, we have received your message.</p>
        <p className="text-sm text-muted-foreground">Our team replies within one working day. Grievances are acknowledged within 48 hours.</p>
      </div>
    );
  }

  return (
    <form
      noValidate
      className="space-y-4"
      onSubmit={form.handleSubmit(async (values) => {
        setError(null);
        try {
          await api.post(endpoints.content.enquiry, values);
          setDone(true);
        } catch (e) {
          setError(e instanceof Error ? e.message : "Something went wrong");
        }
      })}
    >
      {error && <p role="alert" className="rounded-md bg-destructive/10 p-3 text-sm text-destructive">{error}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor="c-name">Name</Label>
          <Input id="c-name" autoComplete="name" {...form.register("full_name")} />
          <FieldError message={errors.full_name?.message} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="c-email">Email</Label>
          <Input id="c-email" type="email" autoComplete="email" {...form.register("email")} />
          <FieldError message={errors.email?.message} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="c-mobile">Mobile (optional)</Label>
          <Input id="c-mobile" type="tel" autoComplete="tel-national" {...form.register("mobile")} />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="c-category">Topic</Label>
          <Controller
            control={form.control}
            name="category"
            render={({ field }) => (
              <Select value={field.value} onValueChange={field.onChange}>
                <SelectTrigger id="c-category" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {CATEGORIES.map((c) => <SelectItem key={c} value={c}>{c}</SelectItem>)}
                </SelectContent>
              </Select>
            )}
          />
        </div>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="c-subject">Subject</Label>
        <Input id="c-subject" {...form.register("subject")} />
        <FieldError message={errors.subject?.message} />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="c-message">Message</Label>
        <Textarea id="c-message" rows={6} {...form.register("message")} />
        <FieldError message={errors.message?.message} />
      </div>
      <Button type="submit" disabled={form.formState.isSubmitting}>Send message</Button>
    </form>
  );
}
