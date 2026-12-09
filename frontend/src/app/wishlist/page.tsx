"use client";

import { useQuery } from "@tanstack/react-query";
import { Heart } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ProductGrid } from "@/features/catalog/product-card";
import { useAuth } from "@/hooks/use-auth";
import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { ProductCard } from "@/types/catalog";

export default function WishlistPage() {
  const { isLoggedIn, isLoading: authLoading } = useAuth();
  const { data, isLoading } = useQuery({
    queryKey: queryKeys.wishlist,
    queryFn: async () => (await api.get<ProductCard[]>(endpoints.wishlist.get)).data,
    enabled: isLoggedIn,
  });

  return (
    <div className="container-page space-y-6 py-8">
      <h1 className="text-3xl font-semibold tracking-tight">Wishlist</h1>
      {!authLoading && !isLoggedIn ? (
        <EmptyState
          icon={Heart}
          title="Log in to see your wishlist"
          action={<Button asChild><Link href="/login?next=/wishlist">Log in</Link></Button>}
        />
      ) : isLoading || authLoading ? (
        <div className="grid grid-cols-2 gap-5 md:grid-cols-4">
          {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="aspect-[3/4] rounded-xl" />)}
        </div>
      ) : data && data.length > 0 ? (
        <ProductGrid products={data} />
      ) : (
        <EmptyState
          icon={Heart}
          title="Nothing saved yet"
          description="Tap the heart on any product to save it here."
          action={<Button asChild variant="outline"><Link href="/products">Browse lenses</Link></Button>}
        />
      )}
    </div>
  );
}
