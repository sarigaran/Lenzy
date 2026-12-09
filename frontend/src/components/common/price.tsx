import { formatINR } from "@/lib/format";
import { cn } from "@/lib/utils";

export function Price({
  price,
  mrp,
  size = "md",
  className,
}: {
  price: number;
  mrp?: number;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const discount = mrp && mrp > price ? Math.round(((mrp - price) / mrp) * 100) : 0;
  return (
    <div className={cn("flex flex-wrap items-baseline gap-x-2", className)}>
      <span className={cn("font-semibold tabular-nums", size === "lg" ? "text-2xl" : size === "sm" ? "text-sm" : "text-base")}>
        {formatINR(price)}
      </span>
      {discount > 0 && (
        <>
          <span className="text-sm text-muted-foreground line-through tabular-nums">
            <span className="sr-only">MRP </span>
            {formatINR(mrp)}
          </span>
          <span className="text-sm font-medium text-emerald-700 dark:text-emerald-400">{discount}% off</span>
        </>
      )}
    </div>
  );
}
