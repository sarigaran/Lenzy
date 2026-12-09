"use client";

import { useMutation } from "@tanstack/react-query";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";

export function ResendVerification() {
  const mutation = useMutation({
    mutationFn: () => api.post(endpoints.auth.resendVerification),
    onSuccess: () => toast.success("Verification email sent"),
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Button variant="link" size="sm" className="h-auto p-0" disabled={mutation.isPending || mutation.isSuccess} onClick={() => mutation.mutate()}>
      {mutation.isSuccess ? "Email sent" : "Resend verification email"}
    </Button>
  );
}
