import { SearchX } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { PAGE_SIZE } from "@/lib/constants";
import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { Facets, ProductCard } from "@/types/catalog";

import { FiltersSheetButton, FiltersSidebar } from "./filters";
import { ProductGrid } from "./product-card";
import { SortSelect } from "./sort-select";

const PASSTHROUGH = ["brand", "lens_type", "replacement_schedule", "price_min", "price_max", "sph", "cyl", "add", "bc", "dia", "in_stock", "q", "sort"] as const;

export type SearchParams = Record<string, string | string[] | undefined>;

function pickFilters(searchParams: SearchParams, fixed: Record<string, string>) {
  const out: Record<string, string> = {};
  for (const key of PASSTHROUGH) {
    const v = searchParams[key];
    if (typeof v === "string" && v) out[key] = v.slice(0, 200);
  }
  return { ...out, ...fixed };
}

function pageHref(searchParams: SearchParams, page: number, basePath: string) {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(searchParams)) if (typeof v === "string" && k !== "page") params.set(k, v);
  if (page > 1) params.set("page", String(page));
  const qs = params.toString();
  return qs ? `${basePath}?${qs}` : basePath;
}

/** Server-rendered listing shared by /products, /categories/[slug] and /brands/[slug]. */
export async function ProductListing({
  searchParams,
  fixed = {},
  basePath,
  hideBrandFilter = false,
}: {
  searchParams: SearchParams;
  fixed?: Record<string, string>;
  basePath: string;
  hideBrandFilter?: boolean;
}) {
  const filters = pickFilters(searchParams, fixed);
  const page = Math.max(1, Number(searchParams.page) || 1);
  const tags = ["products", ...(fixed.brand ? [`brand:${fixed.brand}`] : [])];
  const [list, facets] = await Promise.all([
    publicGet<ProductCard[]>(endpoints.catalog.listProducts, { ...filters, page, page_size: PAGE_SIZE }, { tags }),
    publicGet<Facets>(endpoints.catalog.facets, filters, { tags }),
  ]);
  const total = list.meta?.total ?? 0;
  const pages = Math.ceil(total / PAGE_SIZE);

  return (
    <div className="flex gap-8">
      <Suspense>
        <FiltersSidebar facets={facets.data} hideBrand={hideBrandFilter} />
      </Suspense>
      <div className="min-w-0 flex-1 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Suspense>
            <FiltersSheetButton facets={facets.data} hideBrand={hideBrandFilter} />
          </Suspense>
          <p className="mr-auto text-sm text-muted-foreground lg:mr-0" aria-live="polite">
            {total} {total === 1 ? "product" : "products"}
            {filters.q ? ` for “${filters.q}”` : ""}
          </p>
          <Suspense>
            <SortSelect />
          </Suspense>
        </div>
        {list.data.length === 0 ? (
          <EmptyState
            icon={SearchX}
            title="No lenses match these filters"
            description="Try removing a filter or searching for a different power."
            action={
              <Button asChild variant="outline">
                <Link href={basePath}>Clear all filters</Link>
              </Button>
            }
          />
        ) : (
          <ProductGrid products={list.data} />
        )}
        {pages > 1 && (
          <nav className="flex items-center justify-center gap-2 pt-4" aria-label="Pagination">
            {page > 1 && (
              <Button asChild variant="outline">
                <Link href={pageHref(searchParams, page - 1, basePath)}>Previous</Link>
              </Button>
            )}
            <span className="px-3 text-sm text-muted-foreground">
              Page {page} of {pages}
            </span>
            {page < pages && (
              <Button asChild variant="outline">
                <Link href={pageHref(searchParams, page + 1, basePath)}>Next</Link>
              </Button>
            )}
          </nav>
        )}
      </div>
    </div>
  );
}
