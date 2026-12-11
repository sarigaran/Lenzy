"use client";

import { Clock, FileText, Loader2, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { formatDate } from "@/lib/format";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { OrderDetail } from "@/types/commerce";

import { RxStatusBadge } from "./rx-status-badge";
import { usePrescriptions } from "./use-prescriptions";

const ATTACHABLE = new Set(["Draft", "Submitted", "Under Review", "Approved"]);

function Shell({ tone, icon: Icon, children }: { tone: "amber" | "blue"; icon: typeof FileText; children: React.ReactNode }) {
  const cls =
    tone === "amber"
      ? "border-amber-300 bg-amber-50 dark:border-amber-800 dark:bg-amber-950/40"
      : "border-sky-300 bg-sky-50 dark:border-sky-800 dark:bg-sky-950/40";
  return (
    <div className={`flex gap-3 rounded-xl border p-4 text-sm ${cls}`}>
      <Icon className={`size-5 shrink-0 ${tone === "amber" ? "text-amber-700 dark:text-amber-400" : "text-sky-700 dark:text-sky-400"}`} aria-hidden />
      <div className="min-w-0 flex-1 space-y-3">{children}</div>
    </div>
  );
}

export function OrderRxPanel({ order }: { order: Pick<OrderDetail, "id" | "status" | "prescription"> }) {
  const router = useRouter();
  const rxs = usePrescriptions();
  const [choice, setChoice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const current = order.prescription;

  if (order.status === "Prescription Under Review") {
    return (
      <Shell tone="blue" icon={Clock}>
        <p className="font-medium">Our optometrist is verifying your prescription</p>
        <p className="text-muted-foreground">
          {current ? `Prescription for ${current.patient_name}. ` : ""}This usually takes less than one working day. We&apos;ll ship as soon as it&apos;s verified.
        </p>
      </Shell>
    );
  }
  if (order.status !== "Prescription Pending") return null;

  const options = (rxs.data ?? []).filter((r) => ATTACHABLE.has(r.status) && r.prescription_type === "Contact Lens");
  const selected = choice ?? options[0]?.id ?? null;
  const needsFix = current && (current.review_status === "Needs Info" || current.review_status === "Rejected");

  const attach = async () => {
    if (!selected) return;
    setSaving(true);
    try {
      await api.post(endpoints.orders.attachPrescription, { order: order.id, prescription: selected });
      toast.success("Prescription sent for verification");
      router.refresh();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Couldn't attach the prescription");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Shell tone="amber" icon={FileText}>
      <div className="space-y-1">
        <p className="font-medium">We need your contact lens prescription</p>
        <p className="text-muted-foreground">Your lenses are reserved. Our optometrist verifies the prescription before we ship.</p>
      </div>
      {needsFix && current.review_note && (
        <p role="status" className="rounded-md bg-background/70 p-3">
          <span className="font-medium">{current.review_status === "Needs Info" ? "Our optometrist needs more information: " : "Prescription not accepted: "}</span>
          {current.review_note}
        </p>
      )}
      {options.length > 0 && (
        <RadioGroup value={selected ?? ""} onValueChange={setChoice} className="gap-2">
          {options.map((r) => (
            <Label key={r.id} htmlFor={`orx-${r.id}`} className="flex cursor-pointer items-center gap-3 rounded-lg border bg-background p-3 font-normal">
              <RadioGroupItem id={`orx-${r.id}`} value={r.id} />
              <span className="min-w-0 flex-1">
                <span className="font-medium">{r.patient_name}</span>
                <span className="block text-xs text-muted-foreground">Prescribed {formatDate(r.prescription_date)}</span>
              </span>
              <RxStatusBadge rx={r} />
            </Label>
          ))}
        </RadioGroup>
      )}
      <div className="flex flex-wrap gap-2">
        {options.length > 0 && (
          <Button size="sm" disabled={!selected || saving} onClick={attach}>
            {saving && <Loader2 className="animate-spin" />} Use this prescription
          </Button>
        )}
        {needsFix && current.review_status === "Needs Info" && (
          <Button asChild size="sm" variant="outline">
            <Link href={`/account/prescriptions/${current.id}?order=${order.id}`}>Update prescription</Link>
          </Button>
        )}
        <Button asChild size="sm" variant={options.length ? "outline" : "default"}>
          <Link href={`/account/prescriptions/new?order=${order.id}`}><Plus /> Upload a new prescription</Link>
        </Button>
      </div>
    </Shell>
  );
}
