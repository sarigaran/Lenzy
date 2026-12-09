"use client";

import { useQuery } from "@tanstack/react-query";
import { Star } from "lucide-react";
import Link from "next/link";

import { EmptyState } from "@/components/common/empty-state";
import { RatingStars } from "@/components/common/rating-stars";
import { Badge } from "@/components/ui/badge";
import { formatDate } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { MyReview } from "@/types/account";

const STATUS_VARIANT = { Approved: "default", Pending: "secondary", Rejected: "outline" } as const;

export default function MyReviewsPage() {
  const { data, isLoading } = useQuery({
    queryKey: queryKeys.myReviews,
    queryFn: async () => (await api.get<MyReview[]>(endpoints.reviews.mine)).data,
  });
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">My reviews</h1>
      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading…</p>
      ) : !data?.length ? (
        <EmptyState icon={Star} title="No reviews yet" description="You can review products from your delivered orders." />
      ) : (
        <ul className="divide-y rounded-xl border">
          {data.map((r) => (
            <li key={r.id} className="space-y-1 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Link href={`/products/${r.product.slug}`} className="font-medium hover:text-primary">{r.product.name}</Link>
                <Badge variant={STATUS_VARIANT[r.status]}>{r.status === "Pending" ? "Awaiting moderation" : r.status}</Badge>
              </div>
              <RatingStars rating={r.rating} />
              {r.title && <p className="text-sm font-medium">{r.title}</p>}
              <p className="text-xs text-muted-foreground">{formatDate(r.date)}</p>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
