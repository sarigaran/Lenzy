"use client";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { SORT_OPTIONS } from "@/lib/constants";

import { useFilterParams } from "./use-filter-params";

export function SortSelect() {
  const { searchParams, update } = useFilterParams();
  return (
    <Select value={searchParams.get("sort") ?? "popular"} onValueChange={(v) => update({ sort: v === "popular" ? null : v })}>
      <SelectTrigger className="w-48" aria-label="Sort products">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {SORT_OPTIONS.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
