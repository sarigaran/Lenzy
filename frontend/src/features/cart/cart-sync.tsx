"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { toast } from "sonner";

import { useAuth } from "@/hooks/use-auth";
import { useHydrated } from "@/hooks/use-hydrated";
import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import { useGuestCart } from "@/stores/guest-cart-store";
import type { ServerCart } from "@/types/commerce";

/** After login, move the guest (local) cart into the server cart once, then clear it. */
export function CartSync() {
  const { isLoggedIn } = useAuth();
  const hydrated = useHydrated();
  const lines = useGuestCart((s) => s.lines);
  const clear = useGuestCart((s) => s.clear);
  const qc = useQueryClient();
  const running = useRef(false);

  useEffect(() => {
    if (!isLoggedIn || !hydrated || lines.length === 0 || running.current) return;
    running.current = true;
    const items = lines.map((l) => ({ slug: l.productSlug, variant: l.variant, eye: l.eye, qty: l.qty, line_group: l.lineGroup }));
    api
      .post<ServerCart>(endpoints.cart.mergeGuestCart, { items })
      .then(async ({ data, meta }) => {
        clear();
        // a cart.get started before the merge would overwrite the merged cart: cancel, set, refetch
        await qc.cancelQueries({ queryKey: queryKeys.cart });
        qc.setQueryData(queryKeys.cart, data);
        qc.invalidateQueries({ queryKey: queryKeys.cart });
        const skipped = (meta as unknown as { skipped?: unknown[] } | undefined)?.skipped?.length ?? 0;
        if (skipped) toast.warning(`${skipped} item${skipped > 1 ? "s" : ""} from your saved cart ${skipped > 1 ? "are" : "is"} no longer available.`);
      })
      .catch(() => toast.error("We couldn't move your saved cart to your account. Please add the items again."))
      .finally(() => {
        running.current = false;
      });
  }, [isLoggedIn, hydrated, lines, clear, qc]);

  return null;
}
