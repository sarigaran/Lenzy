"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Heart } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { useAuth } from "@/hooks/use-auth";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { ProductCard } from "@/types/catalog";

export function WishlistButton({ slug }: { slug: string }) {
  const { isLoggedIn } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();

  const { data } = useQuery({
    queryKey: queryKeys.wishlist,
    queryFn: async () => (await api.get<ProductCard[]>(endpoints.wishlist.get)).data,
    enabled: isLoggedIn,
  });
  const saved = !!data?.some((p) => p.slug === slug);

  const mutation = useMutation({
    mutationFn: () => api.post(saved ? endpoints.wishlist.remove : endpoints.wishlist.add, { slug }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: queryKeys.wishlist });
      toast.success(saved ? "Removed from wishlist" : "Saved to wishlist");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  return (
    <Button
      variant="outline"
      size="icon-lg"
      aria-label={saved ? "Remove from wishlist" : "Save to wishlist"}
      aria-pressed={saved}
      disabled={mutation.isPending}
      onClick={() => (isLoggedIn ? mutation.mutate() : router.push(`/login?next=${encodeURIComponent(pathname)}`))}
    >
      <Heart className={cn(saved && "fill-rose-500 text-rose-500")} />
    </Button>
  );
}
