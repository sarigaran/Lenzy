import { ChevronRight } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { cache } from "react";

import { Price } from "@/components/common/price";
import { RatingStars } from "@/components/common/rating-stars";
import { Badge } from "@/components/ui/badge";
import { ProductGrid } from "@/features/catalog/product-card";
import { Gallery } from "@/features/product-detail/gallery";
import { LensConfigurator } from "@/features/product-detail/lens-configurator";
import { ReviewsSection } from "@/features/product-detail/reviews-section";
import { WishlistButton } from "@/features/product-detail/wishlist-button";
import { formatINR } from "@/lib/format";
import { orNull, publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { ProductDetail } from "@/types/catalog";

export const revalidate = 300;

const getProduct = cache(async (slug: string) =>
  orNull(publicGet<ProductDetail>(endpoints.catalog.product, { slug }, { tags: ["products", `product:${slug}`] })),
);

const SPEC_LABELS: Record<string, string> = {
  material: "Material",
  water_content_pct: "Water content (%)",
  dk_t: "Oxygen transmissibility (Dk/t)",
  center_thickness_mm: "Centre thickness (mm)",
  wear_modality: "Wear",
  uv_protection: "UV protection",
  tint: "Tint",
};

export async function generateMetadata({ params }: PageProps<"/products/[slug]">): Promise<Metadata> {
  const { slug } = await params;
  const res = await getProduct(slug);
  if (!res) return { title: "Product not found" };
  const p = res.data;
  return {
    title: p.seo.title,
    description: p.seo.description ?? undefined,
    openGraph: { title: p.seo.title, images: p.images[0] ? [p.images[0].url] : [] },
  };
}

export default async function ProductPage({ params }: PageProps<"/products/[slug]">) {
  const { slug } = await params;
  const res = await getProduct(slug);
  if (!res) notFound();
  const p = res.data;
  const d = p.declarations;

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: p.name,
    brand: { "@type": "Brand", name: p.brand.name },
    image: p.images.map((i) => i.url),
    offers: {
      "@type": "Offer",
      priceCurrency: "INR",
      price: p.price,
      availability: p.in_stock ? "https://schema.org/InStock" : "https://schema.org/OutOfStock",
    },
    ...(p.review_count > 0 && {
      aggregateRating: { "@type": "AggregateRating", ratingValue: p.rating, reviewCount: p.review_count },
    }),
  };

  return (
    <div className="container-page space-y-14 py-8">
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd).replace(/</g, "\\u003c") }} />
      <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-sm text-muted-foreground">
        <Link href="/products" className="hover:text-foreground">Lenses</Link>
        <ChevronRight className="size-4" />
        <Link href={`/brands/${p.brand.slug}`} className="hover:text-foreground">{p.brand.name}</Link>
        <ChevronRight className="size-4" />
        <span className="truncate text-foreground">{p.name}</span>
      </nav>

      <div className="grid gap-10 lg:grid-cols-2">
        <Gallery images={p.images} name={p.name} />
        <div className="space-y-6">
          <div className="space-y-3">
            <Link href={`/brands/${p.brand.slug}`} className="text-sm font-medium uppercase tracking-wide text-primary">
              {p.brand.name}
            </Link>
            <div className="flex items-start justify-between gap-4">
              <h1 className="text-3xl font-semibold tracking-tight">{p.name}</h1>
              <WishlistButton slug={p.slug} />
            </div>
            <RatingStars rating={p.rating} count={p.review_count} />
            <div className="flex flex-wrap gap-2">
              {p.lens_type && <Badge variant="secondary">{p.lens_type}</Badge>}
              {p.replacement_schedule && <Badge variant="secondary">{p.replacement_schedule}</Badge>}
              {d.net_quantity && <Badge variant="secondary">{d.net_quantity}</Badge>}
            </div>
            <div>
              <Price price={p.price} mrp={p.mrp} size="lg" />
              <p className="text-xs text-muted-foreground">MRP {formatINR(d.mrp_inclusive_of_taxes)} inclusive of all taxes · price per box</p>
            </div>
            {p.short_description && <p className="text-muted-foreground">{p.short_description}</p>}
          </div>
          <LensConfigurator product={p} />
        </div>
      </div>

      <div className="grid gap-10 lg:grid-cols-2">
        {p.specification && (
          <section aria-labelledby="spec-heading" className="space-y-3">
            <h2 id="spec-heading" className="text-xl font-semibold">Lens specifications</h2>
            <dl className="divide-y rounded-xl border">
              {Object.entries(p.specification).map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4 px-4 py-2.5 text-sm">
                  <dt className="text-muted-foreground">{SPEC_LABELS[k] ?? k}</dt>
                  <dd className="font-medium">{k === "uv_protection" ? (v ? "Yes" : "No") : String(v)}</dd>
                </div>
              ))}
            </dl>
          </section>
        )}
        {/* Mandatory declarations: Legal Metrology (Packaged Commodities) Rules & CDSCO */}
        <section aria-labelledby="decl-heading" className="space-y-3">
          <h2 id="decl-heading" className="text-xl font-semibold">Product information</h2>
          <dl className="divide-y rounded-xl border text-sm">
            {[
              ["Manufacturer", [d.manufacturer, d.manufacturer_address].filter(Boolean).join(", ")],
              ["Importer", [d.importer, d.importer_address].filter(Boolean).join(", ")],
              ["Country of origin", d.country_of_origin],
              ["Medical device licence", d.device_license_no],
              ["Net quantity", d.net_quantity],
              ["MRP", `${formatINR(d.mrp_inclusive_of_taxes)} (incl. of all taxes)`],
            ]
              .filter(([, v]) => v)
              .map(([k, v]) => (
                <div key={k} className="grid grid-cols-3 gap-4 px-4 py-2.5">
                  <dt className="text-muted-foreground">{k}</dt>
                  <dd className="col-span-2">{v}</dd>
                </div>
              ))}
          </dl>
        </section>
      </div>

      <ReviewsSection slug={p.slug} rating={p.rating} count={p.review_count} />

      {p.related.length > 0 && (
        <section aria-labelledby="related-heading" className="space-y-5">
          <h2 id="related-heading" className="text-xl font-semibold">You may also like</h2>
          <ProductGrid products={p.related} />
        </section>
      )}
    </div>
  );
}
