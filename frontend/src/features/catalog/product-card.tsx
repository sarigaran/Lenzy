import Link from "next/link";

import { Price } from "@/components/common/price";
import { ProductImage } from "@/components/common/product-image";
import { RatingStars } from "@/components/common/rating-stars";
import { Badge } from "@/components/ui/badge";
import type { ProductCard as ProductCardType } from "@/types/catalog";

export function ProductCard({ product, priority = false }: { product: ProductCardType; priority?: boolean }) {
  const meta = [product.replacement_schedule, product.pack_size && product.product_type === "Contact Lens" ? `${product.pack_size} lenses` : null]
    .filter(Boolean)
    .join(" · ");
  return (
    <Link
      href={`/products/${product.slug}`}
      className="group flex flex-col overflow-hidden rounded-xl border bg-card transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      <div className="relative">
        <ProductImage src={product.image} alt={product.name} className="aspect-square" priority={priority} />
        <div className="absolute left-2 top-2 flex flex-col gap-1">
          {product.lens_type && <Badge variant="secondary">{product.lens_type}</Badge>}
          {!product.in_stock && <Badge variant="outline" className="bg-background">Out of stock</Badge>}
        </div>
      </div>
      <div className="flex flex-1 flex-col gap-1.5 p-4">
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{product.brand.name}</p>
        <h3 className="line-clamp-2 font-medium leading-snug group-hover:text-primary">{product.name}</h3>
        {meta && <p className="text-xs text-muted-foreground">{meta}</p>}
        <RatingStars rating={product.rating} count={product.review_count} />
        <Price price={product.price} mrp={product.mrp} className="mt-auto pt-2" />
      </div>
    </Link>
  );
}

export function ProductGrid({ products }: { products: ProductCardType[] }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:gap-5 md:grid-cols-3 xl:grid-cols-4">
      {products.map((p, i) => (
        <ProductCard key={p.id} product={p} priority={i < 4} />
      ))}
    </div>
  );
}
