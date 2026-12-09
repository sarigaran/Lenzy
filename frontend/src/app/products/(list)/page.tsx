import type { Metadata } from "next";

import { ProductListing } from "@/features/catalog/product-listing";

export const metadata: Metadata = {
  title: "Contact lenses",
  description: "Shop daily, monthly, toric, multifocal and coloured contact lenses. Filter by brand, power, base curve and more.",
};

export default async function ProductsPage({ searchParams }: PageProps<"/products">) {
  const params = await searchParams;
  const q = typeof params.q === "string" ? params.q : "";
  return (
    <div className="container-page space-y-6 py-8">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">{q ? "Search results" : "All contact lenses"}</h1>
        <p className="mt-1 text-muted-foreground">Prices include GST. Choose separate powers for each eye on the product page.</p>
      </div>
      <ProductListing searchParams={params} basePath="/products" />
    </div>
  );
}
