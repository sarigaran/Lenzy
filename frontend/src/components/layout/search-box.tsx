"use client";

import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";

import { Input } from "@/components/ui/input";
import { formatINR } from "@/lib/format";
import { queryKeys } from "@/lib/query-keys";
import { api } from "@/services/frappe-client";
import { endpoints } from "@/services/endpoints";

type Suggest = {
  products: { slug: string; name: string; image: string | null; price: number }[];
  brands: { name: string; slug: string }[];
};

export function SearchBox({ onNavigate }: { onNavigate?: () => void }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [debounced, setDebounced] = useState("");
  const [open, setOpen] = useState(false);
  const listId = useId();
  const boxRef = useRef<HTMLFormElement>(null);

  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);

  const { data } = useQuery({
    queryKey: queryKeys.suggest(debounced),
    queryFn: async () => (await api.get<Suggest>(endpoints.catalog.suggest, { q: debounced })).data,
    enabled: debounced.length >= 2,
    staleTime: 60_000,
  });

  const go = () => {
    setOpen(false);
    onNavigate?.();
  };

  return (
    <form
      ref={boxRef}
      role="search"
      className="relative w-full"
      onSubmit={(e) => {
        e.preventDefault();
        if (!q.trim()) return;
        go();
        router.push(`/products?q=${encodeURIComponent(q.trim())}`);
      }}
    >
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
      <Input
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        placeholder="Search lenses, brands…"
        aria-label="Search products"
        aria-controls={listId}
        aria-expanded={open && !!data}
        className="h-10 pl-9"
        maxLength={100}
      />
      {open && debounced.length >= 2 && data && (data.products.length > 0 || data.brands.length > 0) && (
        <div id={listId} className="absolute inset-x-0 top-full z-50 mt-1 overflow-hidden rounded-lg border bg-popover shadow-lg">
          {data.brands.length > 0 && (
            <div className="border-b p-2">
              <p className="px-2 pb-1 text-xs font-medium text-muted-foreground">Brands</p>
              {data.brands.map((b) => (
                <Link key={b.slug} href={`/brands/${b.slug}`} onClick={go} className="block rounded-md px-2 py-1.5 text-sm hover:bg-muted">
                  {b.name}
                </Link>
              ))}
            </div>
          )}
          <div className="p-2">
            {data.products.map((p) => (
              <Link
                key={p.slug}
                href={`/products/${p.slug}`}
                onClick={go}
                className="flex items-center justify-between gap-3 rounded-md px-2 py-1.5 text-sm hover:bg-muted"
              >
                <span className="truncate">{p.name}</span>
                <span className="shrink-0 tabular-nums text-muted-foreground">{formatINR(p.price)}</span>
              </Link>
            ))}
          </div>
        </div>
      )}
    </form>
  );
}
