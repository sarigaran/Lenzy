"use client";

import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import type { LensParams } from "@/types/catalog";

/**
 * Local cart (guests, and logged-in users until the server cart lands in Phase 6).
 * Prices here are display hints only; the server re-prices everything at checkout.
 */
export type CartEye = "Right" | "Left" | "N/A";

export type CartLine = {
  id: string; // unique line id
  lineGroup: string; // pairs left/right eye lines added together
  productSlug: string;
  productName: string;
  image: string | null;
  variant: string;
  sku: string;
  eye: CartEye;
  params: LensParams;
  qty: number;
  unitPrice: number;
  mrp: number;
  requiresPrescription: boolean;
};

const MAX_QTY = 20;

type CartState = {
  lines: CartLine[];
  addLines: (lines: Omit<CartLine, "id">[]) => void;
  updateQty: (id: string, qty: number) => void;
  removeLine: (id: string) => void;
  clear: () => void;
};

const newId = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : String(Date.now() + Math.random()));

export const useGuestCart = create<CartState>()(
  persist(
    (set) => ({
      lines: [],
      addLines: (incoming) =>
        set((state) => {
          const lines = [...state.lines];
          for (const line of incoming) {
            const existing = lines.find((l) => l.variant === line.variant && l.eye === line.eye);
            if (existing) {
              existing.qty = Math.min(MAX_QTY, existing.qty + line.qty);
            } else {
              lines.push({ ...line, id: newId(), qty: Math.min(MAX_QTY, line.qty) });
            }
          }
          return { lines: lines.map((l) => ({ ...l })) };
        }),
      updateQty: (id, qty) =>
        set((state) => ({
          lines: state.lines.map((l) => (l.id === id ? { ...l, qty: Math.max(1, Math.min(MAX_QTY, qty)) } : l)),
        })),
      removeLine: (id) => set((state) => ({ lines: state.lines.filter((l) => l.id !== id) })),
      clear: () => set({ lines: [] }),
    }),
    {
      name: "lc-guest-cart",
      version: 1,
      storage: createJSONStorage(() => {
        try {
          return localStorage;
        } catch {
          // private mode / blocked storage: fall back to in-memory
          const memory = new Map<string, string>();
          return {
            getItem: (k) => memory.get(k) ?? null,
            setItem: (k, v) => void memory.set(k, v),
            removeItem: (k) => void memory.delete(k),
          };
        }
      }),
    },
  ),
);

export function cartTotals(lines: CartLine[]) {
  const subtotal = lines.reduce((sum, l) => sum + l.unitPrice * l.qty, 0);
  const mrpTotal = lines.reduce((sum, l) => sum + l.mrp * l.qty, 0);
  const count = lines.reduce((sum, l) => sum + l.qty, 0);
  return { subtotal, savings: Math.max(0, mrpTotal - subtotal), count };
}
