"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Skeleton } from "@/components/ui/skeleton";
import { queryKeys } from "@/lib/query-keys";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Prescription } from "@/types/commerce";

import { RxReviewNote } from "./rx-list";
import { RxForm } from "./rx-form";

/** Only same-site relative paths are followed after saving (no open redirects). */
function safeNext(next?: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : null;
}

export function RxEditor({ id, order, next }: { id?: string; order?: string; next?: string }) {
  const router = useRouter();
  const qc = useQueryClient();
  const existing = useQuery({
    queryKey: queryKeys.prescription(id ?? "new"),
    queryFn: async () => (await api.get<Prescription>(endpoints.prescriptions.get, { prescription: id })).data,
    enabled: !!id,
  });

  if (id && existing.isLoading) return <Skeleton className="h-96 w-full" />;
  if (id && (existing.error || !existing.data)) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {existing.error instanceof ApiError ? existing.error.message : "Prescription not found"}
      </p>
    );
  }
  if (existing.data && !existing.data.can_edit) {
    return <p className="text-sm text-muted-foreground">This prescription is {existing.data.status.toLowerCase()} and can no longer be edited.</p>;
  }

  const done = (rx: Prescription) => {
    qc.invalidateQueries({ queryKey: queryKeys.prescriptions });
    qc.invalidateQueries({ queryKey: ["checkout-summary"] });
    if (order) qc.invalidateQueries({ queryKey: queryKeys.order(order) });
    toast.success(rx.status === "Draft" ? "Prescription saved as draft" : "Prescription sent for verification");
    router.push(safeNext(next) ?? (order ? `/account/orders/${order}` : "/account/prescriptions"));
    router.refresh();
  };

  return (
    <div className="space-y-4">
      {existing.data && <RxReviewNote rx={existing.data} />}
      <RxForm rx={existing.data} order={order} onSaved={done} onCancel={() => router.back()} />
    </div>
  );
}
