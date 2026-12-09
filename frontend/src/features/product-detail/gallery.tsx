"use client";

import { useState } from "react";

import { ProductImage } from "@/components/common/product-image";
import { cn } from "@/lib/utils";

export function Gallery({ images, name }: { images: { url: string; alt: string }[]; name: string }) {
  const [active, setActive] = useState(0);
  const current = images[active];
  return (
    <div className="space-y-3">
      <ProductImage
        src={current?.url ?? null}
        alt={current?.alt ?? name}
        className="aspect-square rounded-2xl border"
        sizes="(min-width: 1024px) 50vw, 100vw"
        priority
      />
      {images.length > 1 && (
        <div className="flex gap-2" role="tablist" aria-label="Product images">
          {images.map((img, i) => (
            <button
              key={img.url}
              type="button"
              role="tab"
              aria-selected={i === active}
              aria-label={`Image ${i + 1}`}
              onClick={() => setActive(i)}
              className={cn("size-16 overflow-hidden rounded-lg border-2", i === active ? "border-primary" : "border-transparent")}
            >
              <ProductImage src={img.url} alt="" className="size-full" sizes="64px" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
