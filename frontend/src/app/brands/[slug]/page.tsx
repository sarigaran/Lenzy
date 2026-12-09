import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { cache } from "react";

import { ProductListing } from "@/features/catalog/product-listing";
import { orNull, publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { Brand } from "@/types/catalog";

const getBrand = cache(async (slug: string) =>
  orNull(publicGet<Brand>(endpoints.catalog.brand, { slug }, { tags: ["brands", `brand:${slug}`] })),
);

export async function generateMetadata({ params }: PageProps<"/brands/[slug]">): Promise<Metadata> {
  const res = await getBrand((await params).slug);
  return { title: res ? `${res.data.name} contact lenses` : "Brand not found" };
}

export default async function BrandPage({ params, searchParams }: PageProps<"/brands/[slug]">) {
  const { slug } = await params;
  const res = await getBrand(slug);
  if (!res) notFound();
  const brand = res.data;
  return (
    <div className="container-page space-y-6 py-8">
      <div className="space-y-1">
        <h1 className="text-3xl font-semibold tracking-tight">{brand.name}</h1>
        {brand.country_of_origin && <p className="text-sm text-muted-foreground">Made in {brand.country_of_origin}</p>}
      </div>
      <ProductListing searchParams={await searchParams} fixed={{ brand: slug }} basePath={`/brands/${slug}`} hideBrandFilter />
    </div>
  );
}
