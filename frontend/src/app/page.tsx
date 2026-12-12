import { ArrowRight, BadgeCheck, ShieldCheck, Stethoscope, Truck } from "lucide-react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { ProductGrid } from "@/features/catalog/product-card";
import { publicGet } from "@/services/frappe-server";
import { endpoints } from "@/services/endpoints";
import type { HomeFeed } from "@/types/catalog";

export const revalidate = 300;

const TRUST = [
  { icon: BadgeCheck, title: "100% genuine", text: "Sourced from licensed importers and distributors only." },
  { icon: Stethoscope, title: "Prescription checked", text: "Qualified optometrists verify every prescription." },
  { icon: Truck, title: "Fast delivery", text: "In-stock lenses usually arrive in 3 working days." },
  { icon: ShieldCheck, title: "Fresh stock", text: "We never ship lenses close to their expiry date." },
];

const CATEGORY_TILES = [
  { slug: "daily-disposable", title: "Daily disposables", text: "Fresh pair every day", tone: "hover:border-neon-blue/50 hover:shadow-[0_0_32px_-8px_var(--neon-blue)]" },
  { slug: "monthly", title: "Monthly lenses", text: "Comfort that lasts", tone: "hover:border-neon-rose/50 hover:shadow-[0_0_32px_-8px_var(--neon-rose)]" },
  { slug: "toric", title: "Toric for astigmatism", text: "Stable, sharp vision", tone: "hover:border-neon-blue/50 hover:shadow-[0_0_32px_-8px_var(--neon-blue)]" },
  { slug: "coloured", title: "Coloured lenses", text: "Natural-looking shades", tone: "hover:border-neon-rose/50 hover:shadow-[0_0_32px_-8px_var(--neon-rose)]" },
];

async function getHome(): Promise<HomeFeed | null> {
  try {
    return (await publicGet<HomeFeed>(endpoints.catalog.home, undefined, { tags: ["products", "home"] })).data;
  } catch {
    return null;
  }
}

export default async function HomePage() {
  const home = await getHome();
  return (
    <>
      <section className="relative overflow-hidden border-b border-white/10">
        <div className="container-page grid items-center gap-10 py-16 sm:py-24 lg:grid-cols-2">
          <div className="space-y-6">
            <p className="inline-flex items-center gap-2 glass rounded-full px-3 py-1 text-xs font-medium text-muted-foreground">
              <Stethoscope className="size-3.5 text-primary" /> Prescriptions verified by optometrists
            </p>
            <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">
              See clearly. <span className="neon-text">Order with confidence.</span>
            </h1>
            <p className="max-w-lg text-lg text-muted-foreground">
              Genuine daily, monthly, toric and multifocal contact lenses, matched to your exact prescription for each eye.
            </p>
            <div className="flex flex-wrap gap-3">
              <Button asChild size="lg" className="h-11 px-5">
                <Link href="/products">
                  Shop lenses <ArrowRight />
                </Link>
              </Button>
              <Button asChild size="lg" variant="outline" className="h-11 px-5">
                <Link href="/products?in_stock=1">Find my power</Link>
              </Button>
            </div>
          </div>
          <div className="relative mx-auto hidden aspect-square w-full max-w-md lg:block" aria-hidden>
            <div className="absolute inset-0 rounded-full border-[18px] border-neon-blue/30 shadow-[0_0_80px_-10px_var(--neon-blue)]" />
            <div className="absolute inset-12 rounded-full border-[10px] border-neon-rose/45 shadow-[0_0_60px_-10px_var(--neon-rose)]" />
            <div className="glass absolute inset-28 rounded-full" />
            <div className="absolute inset-[42%] rounded-full bg-gradient-to-br from-neon-blue to-neon-rose shadow-[0_0_50px_var(--neon-blue)]" />
          </div>
        </div>
      </section>

      <section className="container-page grid gap-4 py-10 sm:grid-cols-2 lg:grid-cols-4">
        {TRUST.map(({ icon: Icon, title, text }) => (
          <div key={title} className="glass flex gap-3 rounded-2xl p-4">
            <Icon className="size-6 shrink-0 text-primary" aria-hidden />
            <div>
              <p className="font-medium">{title}</p>
              <p className="text-sm text-muted-foreground">{text}</p>
            </div>
          </div>
        ))}
      </section>

      <section className="container-page space-y-5 py-8" aria-labelledby="categories-heading">
        <h2 id="categories-heading" className="text-2xl font-semibold tracking-tight">Shop by type</h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {CATEGORY_TILES.map((c) => (
            <Link key={c.slug} href={`/categories/${c.slug}`} className={`glass group rounded-2xl p-6 transition-all duration-300 hover:-translate-y-1 ${c.tone}`}>
              <p className="text-lg font-semibold">{c.title}</p>
              <p className="text-sm text-muted-foreground">{c.text}</p>
              <p className="mt-6 flex items-center gap-1 text-sm font-medium text-primary">
                Explore <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
              </p>
            </Link>
          ))}
        </div>
      </section>

      {home && home.featured.length > 0 && (
        <section className="container-page space-y-5 py-8" aria-labelledby="featured-heading">
          <div className="flex items-end justify-between">
            <h2 id="featured-heading" className="text-2xl font-semibold tracking-tight">Popular lenses</h2>
            <Link href="/products" className="text-sm font-medium text-primary hover:underline">View all</Link>
          </div>
          <ProductGrid products={home.featured.slice(0, 8)} />
        </section>
      )}

      {home && home.brands.length > 0 && (
        <section className="container-page space-y-5 py-8" aria-labelledby="brands-heading">
          <h2 id="brands-heading" className="text-2xl font-semibold tracking-tight">Brands we carry</h2>
          <div className="flex flex-wrap gap-3">
            {home.brands.map((b) => (
              <Link key={b.slug} href={`/brands/${b.slug}`} className="glass rounded-full px-4 py-2 text-sm transition-colors hover:border-neon-rose/60 hover:text-neon-rose">
                {b.name}
              </Link>
            ))}
          </div>
        </section>
      )}

      {home && home.new_arrivals.length > 0 && (
        <section className="container-page space-y-5 py-8" aria-labelledby="new-heading">
          <h2 id="new-heading" className="text-2xl font-semibold tracking-tight">New arrivals</h2>
          <ProductGrid products={home.new_arrivals.slice(0, 4)} />
        </section>
      )}

      {!home && (
        <section className="container-page py-16 text-center text-muted-foreground">
          Our catalogue is temporarily unavailable. Please try again shortly.
        </section>
      )}
    </>
  );
}
