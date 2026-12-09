import { Package } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "../coming-soon";

export const metadata: Metadata = { title: "Orders", robots: { index: false } };

export default function OrdersPage() {
  return <ComingSoon icon={Package} title="Orders" description="Once you place an order you can track it, download invoices and request returns here." />;
}
