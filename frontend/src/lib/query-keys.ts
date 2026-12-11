import type { LensParams } from "@/types/catalog";

export const queryKeys = {
  me: ["me"] as const,
  wishlist: ["wishlist"] as const,
  myReviews: ["my-reviews"] as const,
  reviews: (slug: string, page: number) => ["reviews", slug, page] as const,
  variant: (slug: string, params: LensParams) => ["variant", slug, params] as const,
  suggest: (q: string) => ["suggest", q] as const,
  cart: ["cart"] as const,
  addresses: ["addresses"] as const,
  orders: (page: number) => ["orders", page] as const,
  order: (id: string) => ["order", id] as const,
  prescriptions: ["prescriptions"] as const,
  prescription: (id: string) => ["prescriptions", id] as const,
  checkoutSummary: (address: string | null, payment: string, rx: string | null, cartKey: string) =>
    ["checkout-summary", address, payment, rx, cartKey] as const,
};
