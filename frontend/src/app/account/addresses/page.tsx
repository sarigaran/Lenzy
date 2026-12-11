import type { Metadata } from "next";

import { AddressBook } from "@/features/account/address-book";

export const metadata: Metadata = { title: "Addresses", robots: { index: false } };

export default function AddressesPage() {
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">Addresses</h1>
      <AddressBook />
    </>
  );
}
