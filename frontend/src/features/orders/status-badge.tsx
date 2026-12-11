import { Badge } from "@/components/ui/badge";
import type { OrderStatus } from "@/types/commerce";

const LABELS: Partial<Record<OrderStatus, string>> = {
  Pending: "Placed",
  "Prescription Pending": "Prescription needed",
  "Prescription Under Review": "Prescription in review",
  "Prescription Approved": "Prescription verified",
  "Supplier Assigned": "Processing",
  "Purchase Order Created": "Processing",
  Dispatched: "Shipped",
  Shipped: "On the way",
};

export function orderStatusLabel(status: OrderStatus): string {
  return LABELS[status] ?? status;
}

export function OrderStatusBadge({ status }: { status: OrderStatus }) {
  const variant = status === "Cancelled" ? "destructive" : status.startsWith("Prescription") ? "outline" : status === "Delivered" ? "default" : "secondary";
  return <Badge variant={variant}>{orderStatusLabel(status)}</Badge>;
}
