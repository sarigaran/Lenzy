"use client";

import { useQuery } from "@tanstack/react-query";

import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Address } from "@/types/commerce";

export function useAddresses(enabled = true) {
  return useQuery({
    queryKey: queryKeys.addresses,
    queryFn: async () => (await api.get<Address[]>(endpoints.account.listAddresses)).data,
    enabled,
  });
}
