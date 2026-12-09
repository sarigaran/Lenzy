import { Star } from "lucide-react";

import { cn } from "@/lib/utils";

export function RatingStars({ rating, count, className }: { rating: number; count?: number; className?: string }) {
  if (!count && count !== undefined) return null;
  return (
    <div className={cn("flex items-center gap-1 text-sm", className)}>
      <span className="flex" aria-label={`Rated ${rating.toFixed(1)} out of 5`}>
        {[1, 2, 3, 4, 5].map((i) => (
          <Star
            key={i}
            aria-hidden
            className={cn("size-3.5", i <= Math.round(rating) ? "fill-amber-400 text-amber-400" : "text-muted-foreground/40")}
          />
        ))}
      </span>
      {count !== undefined && <span className="text-muted-foreground">({count})</span>}
    </div>
  );
}
