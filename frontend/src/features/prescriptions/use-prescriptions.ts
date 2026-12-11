"use client";

import { useQuery } from "@tanstack/react-query";

import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";
import type { Prescription } from "@/types/commerce";

export function usePrescriptions() {
  return useQuery({
    queryKey: queryKeys.prescriptions,
    queryFn: async () => (await api.get<Prescription[]>(endpoints.prescriptions.list)).data,
  });
}

export function rxFileUrl(id: string) {
  return `/api/frappe/${endpoints.prescriptions.download}?prescription=${encodeURIComponent(id)}`;
}
