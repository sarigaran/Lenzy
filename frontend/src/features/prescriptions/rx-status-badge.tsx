import { Badge } from "@/components/ui/badge";
import type { Prescription, RxStatus } from "@/types/commerce";

const LABELS: Record<RxStatus, string> = {
  Draft: "Draft",
  Submitted: "Awaiting verification",
  "Under Review": "Being verified",
  Approved: "Verified",
  Rejected: "Rejected",
  Expired: "Expired",
};

export function rxStatusLabel(rx: Pick<Prescription, "status" | "needs_info">) {
  return rx.needs_info ? "Action needed" : LABELS[rx.status];
}

export function RxStatusBadge({ rx }: { rx: Pick<Prescription, "status" | "needs_info"> }) {
  const variant =
    rx.status === "Approved"
      ? "default"
      : rx.status === "Rejected" || rx.status === "Expired" || rx.needs_info
        ? "destructive"
        : rx.status === "Draft"
          ? "outline"
          : "secondary";
  return <Badge variant={variant}>{rxStatusLabel(rx)}</Badge>;
}
