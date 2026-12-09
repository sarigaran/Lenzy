import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { cache } from "react";

import { ProductListing } from "@/features/catalog/product-listing";
import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { CategoryNode } from "@/types/catalog";

const findCategory = cache(async (slug: string): Promise<CategoryNode | null> => {
  const tree = (await publicGet<CategoryNode[]>(endpoints.catalog.categories, undefined, { tags: ["categories"] })).data;
  const walk = (nodes: CategoryNode[]): CategoryNode | null => {
    for (const n of nodes) {
      if (n.slug === slug) return n;
      const found = walk(n.children);
      if (found) return found;
    }
    return null;
  };
  return walk(tree);
});

export async function generateMetadata({ params }: PageProps<"/categories/[slug]">): Promise<Metadata> {
  const category = await findCategory((await params).slug);
  return { title: category ? `${category.name} contact lenses` : "Category not found" };
}

export default async function CategoryPage({ params, searchParams }: PageProps<"/categories/[slug]">) {
  const { slug } = await params;
  const category = await findCategory(slug);
  if (!category) notFound();
  return (
    <div className="container-page space-y-6 py-8">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">{category.name}</h1>
        <p className="mt-1 text-muted-foreground">{category.product_count} products</p>
      </div>
      <ProductListing searchParams={await searchParams} fixed={{ category: slug }} basePath={`/categories/${slug}`} />
    </div>
  );
}
