import { FileText } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "../coming-soon";

export const metadata: Metadata = { title: "Prescriptions", robots: { index: false } };

export default function PrescriptionsPage() {
  return <ComingSoon icon={FileText} title="Prescriptions" description="Upload and manage your contact lens prescriptions. They are stored privately and only our optometrists can see them." />;
}
