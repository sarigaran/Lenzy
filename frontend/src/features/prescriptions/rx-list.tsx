"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ExternalLink, FileText, Pencil, Plus, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Prescription } from "@/types/commerce";

import { RxStatusBadge } from "./rx-status-badge";
import { RxValues } from "./rx-values";
import { rxFileUrl, usePrescriptions } from "./use-prescriptions";

export function RxReviewNote({ rx }: { rx: Prescription }) {
  if (!rx.review_note) return null;
  return (
    <p role="status" className="rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
      <span className="font-medium">{rx.needs_info ? "Our optometrist needs more information: " : "Not accepted: "}</span>
      {rx.review_note}
    </p>
  );
}

function RxCard({ rx }: { rx: Prescription }) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: queryKeys.prescriptions });
  const run = async (method: string, done: string) => {
    try {
      await api.post(method, { prescription: rx.id });
      toast.success(done);
      refresh();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Something went wrong");
    }
  };

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <CardTitle className="text-base">
            {rx.patient_name}
            {rx.relation !== "Self" && <span className="font-normal text-muted-foreground"> · {rx.relation}</span>}
          </CardTitle>
          <p className="text-xs text-muted-foreground">
            {rx.prescription_type} · Prescribed {formatDate(rx.prescription_date)}
            {rx.expiry_date && ` · valid till ${formatDate(rx.expiry_date)}`}
          </p>
        </div>
        <RxStatusBadge rx={rx} />
      </CardHeader>
      <CardContent className="space-y-4">
        <RxReviewNote rx={rx} />
        <RxValues rx={rx} />
        <div className="flex flex-wrap gap-2">
          {rx.has_file && (
            <Button asChild variant="outline" size="sm">
              <a href={rxFileUrl(rx.id)} target="_blank" rel="noopener noreferrer"><ExternalLink /> View file</a>
            </Button>
          )}
          {rx.can_edit && (
            <Button asChild variant="outline" size="sm">
              <Link href={`/account/prescriptions/${rx.id}`}><Pencil /> Edit</Link>
            </Button>
          )}
          {rx.can_submit && (
            <Button size="sm" onClick={() => run(endpoints.prescriptions.submit, "Sent for verification")}>
              <Send /> Submit for verification
            </Button>
          )}
          {rx.can_delete && (
            <Button
              variant="ghost"
              size="sm"
              className="text-destructive"
              onClick={() => confirm("Delete this prescription?") && run(endpoints.prescriptions.delete, "Prescription deleted")}
            >
              <Trash2 /> Delete
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

export function RxList() {
  const { data, isLoading, error } = usePrescriptions();
  if (isLoading) return <Skeleton className="h-48 w-full" />;
  if (error) return <p role="alert" className="text-sm text-destructive">Couldn&apos;t load your prescriptions.</p>;
  if (!data?.length) {
    return (
      <EmptyState
        icon={FileText}
        title="No prescriptions yet"
        description="Upload your contact lens prescription once and use it for every order. It is stored privately and only our optometrists can see it."
        action={<Button asChild><Link href="/account/prescriptions/new"><Plus /> Upload prescription</Link></Button>}
      />
    );
  }
  return (
    <div className="space-y-4">
      {data.map((rx) => <RxCard key={rx.id} rx={rx} />)}
    </div>
  );
}
