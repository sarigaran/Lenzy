"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Star } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { RatingStars } from "@/components/common/rating-stars";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useAuth } from "@/hooks/use-auth";
import { formatDate } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Review } from "@/types/catalog";

/** Review text is stored HTML-escaped; decode entities and render as plain text (never as HTML). */
function decodeEntities(text: string): string {
  return text
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;|&#x27;/g, "'")
    .replace(/&amp;/g, "&");
}

function WriteReview({ slug }: { slug: string }) {
  const [open, setOpen] = useState(false);
  const [rating, setRating] = useState(0);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const qc = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => api.post(endpoints.reviews.create, { slug, rating, title, body }),
    onSuccess: () => {
      toast.success("Thanks! Your review will appear after moderation.");
      qc.invalidateQueries({ queryKey: queryKeys.myReviews });
      setOpen(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline">Write a review</Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Review this product</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!rating) return toast.error("Choose a rating");
            mutation.mutate();
          }}
        >
          <div className="flex gap-1" role="radiogroup" aria-label="Rating">
            {[1, 2, 3, 4, 5].map((i) => (
              <button key={i} type="button" role="radio" aria-checked={rating === i} aria-label={`${i} stars`} onClick={() => setRating(i)}>
                <Star className={cn("size-7", i <= rating ? "fill-amber-400 text-amber-400" : "text-muted-foreground/40")} />
              </button>
            ))}
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="review-title">Title</Label>
            <Input id="review-title" value={title} maxLength={140} onChange={(e) => setTitle(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="review-body">Your review</Label>
            <Textarea id="review-body" rows={5} value={body} maxLength={3000} onChange={(e) => setBody(e.target.value)} />
          </div>
          <DialogFooter>
            <Button type="submit" disabled={mutation.isPending}>Submit review</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function ReviewsSection({ slug, rating, count }: { slug: string; rating: number; count: number }) {
  const [page, setPage] = useState(1);
  const { isLoggedIn } = useAuth();
  const { data, isLoading } = useQuery({
    queryKey: queryKeys.reviews(slug, page),
    queryFn: () => api.get<Review[]>(endpoints.reviews.list, { slug, page, page_size: 5 }),
  });
  const reviews = data?.data ?? [];
  const total = data?.meta?.total ?? 0;
  const distribution = data?.meta?.distribution ?? {};

  return (
    <section aria-labelledby="reviews-heading" className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 id="reviews-heading" className="text-xl font-semibold">Customer reviews</h2>
          {count > 0 ? (
            <div className="mt-1 flex items-center gap-2">
              <span className="text-2xl font-semibold">{rating.toFixed(1)}</span>
              <RatingStars rating={rating} count={count} />
            </div>
          ) : (
            <p className="mt-1 text-sm text-muted-foreground">No reviews yet. Reviews come from verified buyers.</p>
          )}
        </div>
        {isLoggedIn && <WriteReview slug={slug} />}
      </div>
      {count > 0 && (
        <div className="max-w-sm space-y-1">
          {[5, 4, 3, 2, 1].map((star) => {
            const n = distribution[String(star)] ?? 0;
            return (
              <div key={star} className="flex items-center gap-2 text-xs">
                <span className="w-6">{star}★</span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                  <div className="h-full bg-amber-400" style={{ width: `${total ? (n / total) * 100 : 0}%` }} />
                </div>
                <span className="w-6 text-right tabular-nums text-muted-foreground">{n}</span>
              </div>
            );
          })}
        </div>
      )}
      {isLoading ? (
        <p className="text-sm text-muted-foreground">Loading reviews…</p>
      ) : (
        <ul className="divide-y">
          {reviews.map((r) => (
            <li key={r.id} className="space-y-1 py-4">
              <div className="flex items-center gap-2">
                <RatingStars rating={r.rating} />
                {r.title && <p className="font-medium">{decodeEntities(r.title)}</p>}
              </div>
              {r.body && <p className="whitespace-pre-line text-sm text-muted-foreground">{decodeEntities(r.body)}</p>}
              <p className="flex items-center gap-1 text-xs text-muted-foreground">
                {r.author} · {formatDate(r.date)}
                {r.verified_purchase && (
                  <span className="flex items-center gap-0.5 text-emerald-700 dark:text-emerald-400">
                    <BadgeCheck className="size-3.5" /> Verified purchase
                  </span>
                )}
              </p>
            </li>
          ))}
        </ul>
      )}
      {total > 5 && (
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" disabled={page === 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
          <span className="text-sm text-muted-foreground">Page {page} of {Math.ceil(total / 5)}</span>
          <Button variant="outline" size="sm" disabled={page * 5 >= total} onClick={() => setPage((p) => p + 1)}>Next</Button>
        </div>
      )}
    </section>
  );
}
