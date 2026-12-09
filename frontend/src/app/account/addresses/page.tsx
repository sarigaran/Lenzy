import { MapPin } from "lucide-react";
import type { Metadata } from "next";

import { ComingSoon } from "../coming-soon";

export const metadata: Metadata = { title: "Addresses", robots: { index: false } };

export default function AddressesPage() {
  return <ComingSoon icon={MapPin} title="Addresses" description="Save delivery and billing addresses for faster checkout." />;
}
