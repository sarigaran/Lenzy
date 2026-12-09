import type { LensParams } from "@/types/catalog";

export const queryKeys = {
  me: ["me"] as const,
  wishlist: ["wishlist"] as const,
  myReviews: ["my-reviews"] as const,
  reviews: (slug: string, page: number) => ["reviews", slug, page] as const,
  variant: (slug: string, params: LensParams) => ["variant", slug, params] as const,
  suggest: (q: string) => ["suggest", q] as const,
};
