import type { Metadata } from "next";

import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { StoreInfo } from "@/types/account";

export const metadata: Metadata = { title: "Privacy policy" };
export const revalidate = 3600;

export default async function PrivacyPage() {
  const info = (await publicGet<StoreInfo>(endpoints.content.storeInfo, undefined, { revalidate: 3600, tags: ["store"] })).data;
  return (
    <article className="container-page max-w-3xl space-y-6 py-12 text-sm leading-relaxed">
      <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200">
        Draft placeholder. The final privacy notice must be prepared and approved by legal counsel under the Digital Personal Data Protection Act, 2023 before launch.
      </div>
      <h1 className="text-3xl font-semibold tracking-tight">Privacy policy</h1>
      <p className="text-muted-foreground">Version {info.policies.privacy_policy_version}</p>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">What we collect and why</h2>
        <p>Your name, contact details and addresses to deliver orders; your contact lens prescription (health data) so a qualified optometrist can check that the lenses ordered match it; and order and payment records required by tax law.</p>
      </section>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Your rights</h2>
        <p>You can access, correct or ask us to erase your data, withdraw consent for marketing at any time, and raise a grievance with our grievance officer{info.grievance_officer.email ? ` at ${info.grievance_officer.email}` : ""}.</p>
      </section>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Who sees your data</h2>
        <p>Prescriptions are visible only to you and our optometrists. Delivery partners and fulfilment suppliers receive only the details needed to deliver your order.</p>
      </section>
    </article>
  );
}
