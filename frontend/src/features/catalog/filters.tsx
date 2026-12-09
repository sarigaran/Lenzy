"use client";

import { SlidersHorizontal, X } from "lucide-react";
import { useState } from "react";

import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { Switch } from "@/components/ui/switch";
import type { Facets } from "@/types/catalog";

import { useFilterParams } from "./use-filter-params";

const FILTER_KEYS = ["brand", "lens_type", "replacement_schedule", "bc", "dia", "price_min", "price_max", "sph", "in_stock"];

function CheckList({ name, options, hide }: { name: string; options: Facets["brands"]; hide?: boolean }) {
  const { getList, toggle } = useFilterParams();
  const selected = getList(name);
  if (hide || options.length === 0) return <p className="text-sm text-muted-foreground">No options</p>;
  return (
    <ul className="space-y-2">
      {options.map((o) => {
        const value = String(o.value);
        const id = `${name}-${value}`;
        return (
          <li key={value} className="flex items-center gap-2">
            <Checkbox id={id} checked={selected.includes(value)} onCheckedChange={() => toggle(name, value)} />
            <Label htmlFor={id} className="flex flex-1 cursor-pointer justify-between font-normal">
              <span>{o.label ?? (typeof o.value === "number" ? o.value.toFixed(1) : o.value)}</span>
              <span className="text-xs text-muted-foreground tabular-nums">{o.count}</span>
            </Label>
          </li>
        );
      })}
    </ul>
  );
}

function PriceRange({ facets }: { facets: Facets }) {
  const { searchParams, update } = useFilterParams();
  const [min, setMin] = useState(searchParams.get("price_min") ?? "");
  const [max, setMax] = useState(searchParams.get("price_max") ?? "");
  return (
    <form
      className="flex items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        update({ price_min: min || null, price_max: max || null });
      }}
    >
      <div className="grid gap-1">
        <Label htmlFor="price-min" className="text-xs">Min ₹</Label>
        <Input id="price-min" inputMode="numeric" value={min} onChange={(e) => setMin(e.target.value.replace(/\D/g, ""))} placeholder={String(Math.floor(facets.price.min))} />
      </div>
      <div className="grid gap-1">
        <Label htmlFor="price-max" className="text-xs">Max ₹</Label>
        <Input id="price-max" inputMode="numeric" value={max} onChange={(e) => setMax(e.target.value.replace(/\D/g, ""))} placeholder={String(Math.ceil(facets.price.max))} />
      </div>
      <Button type="submit" variant="outline">Go</Button>
    </form>
  );
}

function PowerFilter() {
  const { searchParams, update } = useFilterParams();
  const [sph, setSph] = useState(searchParams.get("sph") ?? "");
  return (
    <form
      className="flex items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        const n = Number(sph);
        update({ sph: sph && Number.isFinite(n) ? n.toFixed(2) : null });
      }}
    >
      <div className="grid flex-1 gap-1">
        <Label htmlFor="sph" className="text-xs">Your power (SPH), e.g. -2.75</Label>
        <Input id="sph" inputMode="decimal" value={sph} onChange={(e) => setSph(e.target.value.replace(/[^\d.+-]/g, ""))} />
      </div>
      <Button type="submit" variant="outline">Apply</Button>
    </form>
  );
}

function FilterPanel({ facets, hideBrand }: { facets: Facets; hideBrand?: boolean }) {
  const { searchParams, update } = useFilterParams();
  const inStock = searchParams.get("in_stock") === "1";
  const active = FILTER_KEYS.some((k) => searchParams.get(k));
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Switch id="in-stock" checked={inStock} onCheckedChange={(v) => update({ in_stock: v ? "1" : null })} />
          <Label htmlFor="in-stock">In stock only ({facets.in_stock})</Label>
        </div>
        {active && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => update(Object.fromEntries(FILTER_KEYS.map((k) => [k, null])))}
          >
            <X /> Clear
          </Button>
        )}
      </div>
      <Accordion type="multiple" defaultValue={["brand", "lens_type", "power", "price"]}>
        {!hideBrand && (
          <AccordionItem value="brand">
            <AccordionTrigger>Brand</AccordionTrigger>
            <AccordionContent><CheckList name="brand" options={facets.brands} /></AccordionContent>
          </AccordionItem>
        )}
        <AccordionItem value="lens_type">
          <AccordionTrigger>Lens type</AccordionTrigger>
          <AccordionContent><CheckList name="lens_type" options={facets.lens_types} /></AccordionContent>
        </AccordionItem>
        <AccordionItem value="power">
          <AccordionTrigger>Power</AccordionTrigger>
          <AccordionContent><PowerFilter /></AccordionContent>
        </AccordionItem>
        <AccordionItem value="replacement_schedule">
          <AccordionTrigger>Replacement</AccordionTrigger>
          <AccordionContent><CheckList name="replacement_schedule" options={facets.replacement_schedules} /></AccordionContent>
        </AccordionItem>
        <AccordionItem value="price">
          <AccordionTrigger>Price</AccordionTrigger>
          {/* re-mount when the URL changes so inputs reflect the active filter */}
          <AccordionContent>
            <PriceRange key={`${searchParams.get("price_min")}-${searchParams.get("price_max")}`} facets={facets} />
          </AccordionContent>
        </AccordionItem>
        <AccordionItem value="bc">
          <AccordionTrigger>Base curve</AccordionTrigger>
          <AccordionContent><CheckList name="bc" options={facets.base_curves} /></AccordionContent>
        </AccordionItem>
        <AccordionItem value="dia">
          <AccordionTrigger>Diameter</AccordionTrigger>
          <AccordionContent><CheckList name="dia" options={facets.diameters} /></AccordionContent>
        </AccordionItem>
      </Accordion>
    </div>
  );
}

export function FiltersSidebar({ facets, hideBrand }: { facets: Facets; hideBrand?: boolean }) {
  return (
    <aside className="hidden w-64 shrink-0 lg:block" aria-label="Filters">
      <FilterPanel facets={facets} hideBrand={hideBrand} />
    </aside>
  );
}

export function FiltersSheetButton({ facets, hideBrand }: { facets: Facets; hideBrand?: boolean }) {
  return (
    <Sheet>
      <SheetTrigger asChild>
        <Button variant="outline" className="lg:hidden">
          <SlidersHorizontal /> Filters
        </Button>
      </SheetTrigger>
      <SheetContent side="left" className="w-full overflow-y-auto sm:max-w-sm">
        <SheetHeader>
          <SheetTitle>Filters</SheetTitle>
        </SheetHeader>
        <div className="px-4 pb-6">
          <FilterPanel facets={facets} hideBrand={hideBrand} />
        </div>
      </SheetContent>
    </Sheet>
  );
}
