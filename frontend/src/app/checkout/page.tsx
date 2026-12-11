import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { CheckoutFlow } from "@/features/checkout/checkout-flow";
import { FrappeError, sessionGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";

export const metadata: Metadata = { title: "Checkout", robots: { index: false } };
export const dynamic = "force-dynamic";

export default async function CheckoutPage() {
  try {
    await sessionGet(endpoints.auth.me);
  } catch (e) {
    if (e instanceof FrappeError && (e.status === 401 || e.status === 403)) redirect("/login?next=/checkout");
    throw e;
  }
  return <CheckoutFlow />;
}
