import type { Metadata } from "next";
import Link from "next/link";

import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { Brand } from "@/types/catalog";

export const metadata: Metadata = { title: "Brands" };
export const revalidate = 300;

export default async function BrandsPage() {
  const brands = (await publicGet<Brand[]>(endpoints.catalog.brands, undefined, { tags: ["brands"] })).data;
  return (
    <div className="container-page space-y-6 py-8">
      <h1 className="text-3xl font-semibold tracking-tight">Brands</h1>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {brands.map((b) => (
          <Link key={b.slug} href={`/brands/${b.slug}`} className="flex items-center justify-between rounded-xl border p-5 transition-shadow hover:shadow-md">
            <div>
              <p className="font-semibold">{b.name}</p>
              {b.country_of_origin && <p className="text-sm text-muted-foreground">{b.country_of_origin}</p>}
            </div>
            <span className="text-sm text-muted-foreground">{b.product_count ?? 0} products</span>
          </Link>
        ))}
      </div>
    </div>
  );
}
