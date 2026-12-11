"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo } from "react";
import { toast } from "sonner";

import { useAuth } from "@/hooks/use-auth";
import { useHydrated } from "@/hooks/use-hydrated";
import { queryKeys } from "@/lib/query-keys";
import { ApiError, api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import { type CartLine, cartTotals, useGuestCart } from "@/stores/guest-cart-store";
import type { LensParams } from "@/types/catalog";
import type { CartLineView, CartTotals, ServerCart, ServerCartLine } from "@/types/commerce";

export type AddToCartInput =
  | { kind: "lens"; slug: string; right?: { params: LensParams; qty: number }; left?: { params: LensParams; qty: number }; guestLines: Omit<CartLine, "id">[] }
  | { kind: "single"; slug: string; variant: string; qty: number; guestLines: Omit<CartLine, "id">[] };

function fromServer(line: ServerCartLine): CartLineView {
  return {
    id: line.id,
    lineGroup: line.line_group,
    eye: line.eye,
    productSlug: line.product.slug,
    productName: line.product.name,
    image: line.product.image,
    sku: line.sku,
    params: line.params,
    qty: line.qty,
    unitPrice: line.unit_price,
    mrp: line.mrp,
    requiresPrescription: line.product.requires_prescription,
  };
}

function fromGuest(line: CartLine): CartLineView {
  return {
    id: line.id,
    lineGroup: line.lineGroup,
    eye: line.eye,
    productSlug: line.productSlug,
    productName: line.productName,
    image: line.image,
    sku: line.sku,
    params: line.params,
    qty: line.qty,
    unitPrice: line.unitPrice,
    mrp: line.mrp,
    requiresPrescription: line.requiresPrescription,
  };
}

function errorMessage(e: unknown) {
  return e instanceof ApiError ? e.message : "Something went wrong. Please try again.";
}

/**
 * One cart API for the UI. Logged-in customers use the server cart (priced by the backend);
 * guests use the local store, which is merged into the server cart after login (see CartSync).
 */
export function useCart() {
  const { isLoggedIn, isLoading: authLoading } = useAuth();
  const hydrated = useHydrated();
  const qc = useQueryClient();
  const guest = useGuestCart();

  const server = useQuery({
    queryKey: queryKeys.cart,
    queryFn: async () => (await api.get<ServerCart>(endpoints.cart.get)).data,
    enabled: isLoggedIn,
    staleTime: 15_000,
  });

  const setCart = useCallback((cart: ServerCart) => qc.setQueryData(queryKeys.cart, cart), [qc]);

  const mutate = useMutation({
    mutationFn: async ({ method, body }: { method: string; body: Record<string, unknown> }) =>
      (await api.post<ServerCart>(method, body)).data,
    onSuccess: setCart,
    onError: (e) => toast.error(errorMessage(e)),
  });

  const lines: CartLineView[] = useMemo(() => {
    if (isLoggedIn) return (server.data?.lines ?? []).map(fromServer);
    return hydrated ? guest.lines.map(fromGuest) : [];
  }, [isLoggedIn, server.data, hydrated, guest.lines]);

  const guestTotals = cartTotals(hydrated ? guest.lines : []);
  const totals: CartTotals | null = isLoggedIn ? (server.data?.totals ?? null) : null;
  const count = isLoggedIn ? (server.data?.count ?? 0) : guestTotals.count;

  const add = useCallback(
    async (input: AddToCartInput) => {
      if (!isLoggedIn) {
        guest.addLines(input.guestLines);
        return true;
      }
      const body =
        input.kind === "lens"
          ? { slug: input.slug, right: input.right, left: input.left }
          : { slug: input.slug, variant: input.variant, qty: input.qty };
      try {
        await mutate.mutateAsync({ method: endpoints.cart.addItem, body });
        return true;
      } catch {
        return false;
      }
    },
    [isLoggedIn, guest, mutate],
  );

  const updateQty = useCallback(
    (id: string, qty: number) => {
      if (!isLoggedIn) return guest.updateQty(id, qty);
      mutate.mutate({ method: endpoints.cart.updateItem, body: { line: id, qty } });
    },
    [isLoggedIn, guest, mutate],
  );

  const remove = useCallback(
    (id: string) => {
      if (!isLoggedIn) return guest.removeLine(id);
      mutate.mutate({ method: endpoints.cart.removeItem, body: { line: id } });
    },
    [isLoggedIn, guest, mutate],
  );

  const applyCoupon = useCallback(
    async (code: string) => {
      const cart = (await api.post<ServerCart>(endpoints.cart.applyCoupon, { code })).data;
      setCart(cart);
      return cart;
    },
    [setCart],
  );

  const removeCoupon = useCallback(() => mutate.mutate({ method: endpoints.cart.removeCoupon, body: {} }), [mutate]);

  return {
    isServer: isLoggedIn,
    isLoading: authLoading || (isLoggedIn && server.isLoading) || !hydrated,
    isMutating: mutate.isPending,
    lines,
    count,
    totals,
    subtotal: totals?.subtotal ?? guestTotals.subtotal,
    savings: totals?.savings_on_mrp ?? guestTotals.savings,
    requiresPrescription: lines.some((l) => l.requiresPrescription),
    add,
    updateQty,
    remove,
    applyCoupon,
    removeCoupon,
  };
}
