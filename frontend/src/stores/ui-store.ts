"use client";

import { create } from "zustand";

type UiState = {
  cartOpen: boolean;
  mobileNavOpen: boolean;
  setCartOpen: (open: boolean) => void;
  setMobileNavOpen: (open: boolean) => void;
};

export const useUi = create<UiState>()((set) => ({
  cartOpen: false,
  mobileNavOpen: false,
  setCartOpen: (cartOpen) => set({ cartOpen }),
  setMobileNavOpen: (mobileNavOpen) => set({ mobileNavOpen }),
}));
