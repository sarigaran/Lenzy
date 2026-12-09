import { Construction } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Checkout" };

export default function CheckoutPage() {
  return (
    <div className="container-page py-12">
      <EmptyState
        icon={Construction}
        title="Online checkout is coming soon"
        description="Your cart is saved on this device. Address, prescription and payment steps are being set up."
        action={<Button asChild variant="outline"><Link href="/cart">Back to cart</Link></Button>}
      />
    </div>
  );
}
