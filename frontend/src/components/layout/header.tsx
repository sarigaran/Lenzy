"use client";

import { Heart, LogOut, Menu, ShoppingBag, User } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/hooks/use-cart";
import { NAV_CATEGORIES, STORE_NAME } from "@/lib/constants";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui-store";

import { CartDrawer } from "./cart-drawer";
import { SearchBox } from "./search-box";

function Logo() {
  return (
    <Link href="/" className="flex shrink-0 items-center gap-2 font-semibold tracking-tight">
      <span className="grid size-8 place-items-center rounded-full border-2 border-neon-blue shadow-[0_0_14px_-2px_var(--neon-blue)]">
        <span className="size-3 rounded-full bg-neon-rose shadow-[0_0_10px_var(--neon-rose)]" />
      </span>
      <span className="text-lg">{STORE_NAME}</span>
    </Link>
  );
}

export function Header() {
  const router = useRouter();
  const pathname = usePathname();
  const isActive = (href: string) => pathname === href || pathname.startsWith(`${href}/`);
  const navLinkClass = (href: string) =>
    cn(
      "relative flex h-full items-center border-b-2 transition-colors",
      isActive(href)
        ? "border-neon-blue font-medium text-neon-blue [text-shadow:0_0_12px_var(--neon-blue)]"
        : "border-transparent text-muted-foreground hover:text-foreground",
    );
  const { profile, isLoggedIn, logout } = useAuth();
  const { count } = useCart();
  const { cartOpen, setCartOpen, mobileNavOpen, setMobileNavOpen } = useUi();

  return (
    <header className="sticky top-0 z-40 border-b border-white/10 bg-background/55 shadow-[inset_0_-1px_0_0_oklch(1_0_0/6%)] backdrop-blur-2xl backdrop-saturate-150">
      <div className="bg-gradient-to-r from-neon-blue via-[oklch(0.7_0.22_300)] to-neon-rose px-4 py-1.5 text-center text-xs font-medium text-primary-foreground">
        Genuine lenses · Prescriptions verified by optometrists · Free delivery on eligible orders
      </div>
      <div className="container-page flex h-16 items-center gap-4">
        <Button
          variant="ghost"
          size="icon"
          className="lg:hidden"
          aria-label="Open menu"
          onClick={() => setMobileNavOpen(true)}
        >
          <Menu />
        </Button>
        <Logo />
        <div className="mx-4 hidden max-w-xl flex-1 md:block">
          <SearchBox />
        </div>
        <nav className="ml-auto flex items-center gap-1" aria-label="Account and cart">
          <Button variant="ghost" size="icon" asChild aria-label="Wishlist">
            <Link href={isLoggedIn ? "/wishlist" : "/login?next=/wishlist"}>
              <Heart />
            </Link>
          </Button>
          {isLoggedIn ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon" aria-label="Account menu">
                  <User />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-56">
                <DropdownMenuLabel className="truncate">Hi, {profile?.full_name.split(" ")[0]}</DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <Link href="/account">My account</Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link href="/account/orders">Orders</Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild>
                  <Link href="/account/prescriptions">Prescriptions</Link>
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onSelect={async () => {
                    await logout();
                    router.push("/");
                    router.refresh();
                  }}
                >
                  <LogOut /> Log out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          ) : (
            <Button variant="ghost" size="sm" asChild className="hidden sm:inline-flex">
              <Link href="/login">Log in</Link>
            </Button>
          )}
          <Button
            variant="ghost"
            size="icon"
            className="relative"
            aria-label={`Cart, ${count} items`}
            onClick={() => setCartOpen(true)}
          >
            <ShoppingBag />
            {count > 0 && (
              <span className="absolute -right-0.5 -top-0.5 grid min-w-4 place-items-center rounded-full bg-neon-rose px-1 text-[10px] font-semibold text-white shadow-[0_0_10px_var(--neon-rose)]">
                {count}
              </span>
            )}
          </Button>
        </nav>
      </div>
      <div className="container-page pb-3 md:hidden">
        <SearchBox />
      </div>
      <nav className="hidden border-t lg:block" aria-label="Categories">
        <div className="container-page flex h-11 items-center gap-6 text-sm">
          {NAV_CATEGORIES.map((c) => (
            <Link
              key={c.slug}
              href={`/categories/${c.slug}`}
              aria-current={isActive(`/categories/${c.slug}`) ? "page" : undefined}
              className={navLinkClass(`/categories/${c.slug}`)}
            >
              {c.label}
            </Link>
          ))}
          <Link
            href="/brands"
            aria-current={isActive("/brands") ? "page" : undefined}
            className={navLinkClass("/brands")}
          >
            Brands
          </Link>
          <Link href="/products" className="ml-auto font-medium text-primary hover:underline">
            Shop all lenses
          </Link>
        </div>
      </nav>

      <Sheet open={mobileNavOpen} onOpenChange={setMobileNavOpen}>
        <SheetContent side="left" className="w-80">
          <SheetHeader>
            <SheetTitle>Menu</SheetTitle>
          </SheetHeader>
          <div className="flex flex-col gap-1 px-4">
            {[...NAV_CATEGORIES.map((c) => ({ href: `/categories/${c.slug}`, label: c.label })),
              { href: "/brands", label: "Brands" },
              { href: "/products", label: "Shop all" },
              { href: isLoggedIn ? "/account" : "/login", label: isLoggedIn ? "My account" : "Log in" },
              { href: "/faq", label: "FAQ" },
              { href: "/contact", label: "Contact" }].map((item) => (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setMobileNavOpen(false)}
                aria-current={isActive(item.href) ? "page" : undefined}
                className={cn(
                  "rounded-md px-2 py-2.5 text-sm hover:bg-white/10",
                  isActive(item.href) && "bg-neon-blue/15 font-medium text-neon-blue",
                )}
              >
                {item.label}
              </Link>
            ))}
          </div>
        </SheetContent>
      </Sheet>

      <CartDrawer open={cartOpen} onOpenChange={setCartOpen} />
    </header>
  );
}
