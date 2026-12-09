import { Mail, ShieldAlert } from "lucide-react";
import type { Metadata } from "next";

import { ContactForm } from "@/features/content/contact-form";
import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { StoreInfo } from "@/types/account";

export const metadata: Metadata = { title: "Contact us" };
export const revalidate = 3600;

export default async function ContactPage() {
  const info = (await publicGet<StoreInfo>(endpoints.content.storeInfo, undefined, { revalidate: 3600, tags: ["store"] })).data;
  return (
    <div className="container-page grid gap-10 py-10 lg:grid-cols-[1fr_360px]">
      <div className="space-y-6">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Contact us</h1>
          <p className="mt-1 text-muted-foreground">Questions about an order, a prescription or a product? We are here to help.</p>
        </div>
        <ContactForm />
      </div>
      <aside className="space-y-4">
        <div className="space-y-2 rounded-xl border p-5 text-sm">
          <p className="flex items-center gap-2 font-semibold"><Mail className="size-4 text-primary" /> Registered office</p>
          <p>{info.seller.legal_name}</p>
          <p className="text-muted-foreground">{info.seller.address}</p>
        </div>
        {info.grievance_officer.name && (
          <div className="space-y-2 rounded-xl border p-5 text-sm">
            <p className="flex items-center gap-2 font-semibold"><ShieldAlert className="size-4 text-primary" /> Grievance officer</p>
            <p>{info.grievance_officer.name}</p>
            {info.grievance_officer.email && <a className="block text-primary hover:underline" href={`mailto:${info.grievance_officer.email}`}>{info.grievance_officer.email}</a>}
            {info.grievance_officer.phone && <p>{info.grievance_officer.phone}</p>}
            <p className="text-xs text-muted-foreground">Complaints are acknowledged within 48 hours and resolved within one month.</p>
          </div>
        )}
        <p className="rounded-xl bg-muted/50 p-4 text-xs text-muted-foreground">
          Experiencing eye pain, redness or blurred vision while wearing lenses? Remove them and consult an eye care professional immediately. You can report it to us under “Adverse Event”.
        </p>
      </aside>
    </div>
  );
}
