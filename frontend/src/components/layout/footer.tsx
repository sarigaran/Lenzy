import Link from "next/link";

import { STORE_NAME } from "@/lib/constants";
import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { StoreInfo } from "@/types/account";

async function getStoreInfo(): Promise<StoreInfo | null> {
  try {
    return (await publicGet<StoreInfo>(endpoints.content.storeInfo, undefined, { revalidate: 3600, tags: ["store"] })).data;
  } catch {
    return null;
  }
}

const LINKS = {
  Shop: [
    { href: "/products", label: "All lenses" },
    { href: "/categories/daily-disposable", label: "Daily disposables" },
    { href: "/categories/toric", label: "Toric" },
    { href: "/brands", label: "Brands" },
  ],
  Help: [
    { href: "/faq", label: "FAQ" },
    { href: "/contact", label: "Contact us" },
    { href: "/account/orders", label: "Track order" },
    { href: "/about", label: "About us" },
  ],
};

export async function Footer() {
  const info = await getStoreInfo();
  return (
    <footer className="mt-24 border-t border-white/10 bg-white/[0.03] backdrop-blur-xl">
      <div className="container-page grid gap-10 py-12 sm:grid-cols-2 lg:grid-cols-4">
        <div className="space-y-3">
          <p className="text-lg font-semibold">{STORE_NAME}</p>
          <p className="text-sm text-muted-foreground">
            Genuine contact lenses delivered across India, with prescriptions checked by qualified optometrists.
          </p>
        </div>
        {Object.entries(LINKS).map(([title, links]) => (
          <div key={title}>
            <p className="mb-3 text-sm font-semibold">{title}</p>
            <ul className="space-y-2 text-sm text-muted-foreground">
              {links.map((l) => (
                <li key={l.href}>
                  <Link href={l.href} className="hover:text-foreground">
                    {l.label}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        ))}
        {/* Seller and grievance officer details: Consumer Protection (E-Commerce) Rules, 2020 */}
        <div className="space-y-2 text-sm text-muted-foreground">
          <p className="font-semibold text-foreground">Seller information</p>
          {info?.seller.legal_name ? (
            <>
              <p>{info.seller.legal_name}</p>
              {info.seller.address && <p>{info.seller.address}</p>}
              {info.seller.gstin && <p>GSTIN: {info.seller.gstin}</p>}
              {info.seller.medical_device_license_no && <p>Medical device licence: {info.seller.medical_device_license_no}</p>}
            </>
          ) : (
            <p>Seller details will appear here.</p>
          )}
          {info?.grievance_officer.name && (
            <div className="pt-2">
              <p className="font-semibold text-foreground">Grievance officer</p>
              <p>{info.grievance_officer.name}</p>
              {info.grievance_officer.email && (
                <a className="block hover:text-foreground" href={`mailto:${info.grievance_officer.email}`}>
                  {info.grievance_officer.email}
                </a>
              )}
              {info.grievance_officer.phone && <p>{info.grievance_officer.phone}</p>}
            </div>
          )}
        </div>
      </div>
      <div className="border-t">
        <div className="container-page flex flex-col gap-2 py-4 text-xs text-muted-foreground sm:flex-row sm:justify-between">
          <p>© {new Date().getFullYear()} {info?.seller.legal_name ?? STORE_NAME}. All prices include GST.</p>
          <p>Contact lenses are medical devices. Use only as directed by your eye care professional.</p>
        </div>
      </div>
    </footer>
  );
}
