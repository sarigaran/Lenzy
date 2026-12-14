# Lens Commerce — Architecture & Planning

Contact lens e-commerce platform for the Indian market.
Next.js storefront + Frappe (`lens_commerce` app) backend + MariaDB, modular monolith.

| # | Document | Covers |
|---|----------|--------|
| 1 | [01-architecture.md](01-architecture.md) | System architecture, runtime topology, request flow, key design decisions |
| 2 | [02-folder-structure.md](02-folder-structure.md) | Repo layout, Frappe app layout, Next.js layout |
| 3 | [03-doctypes.md](03-doctypes.md) | Every DocType: fields, naming, controllers, permissions |
| 4 | [04-relationships.md](04-relationships.md) | ER diagram, cardinalities, integrity rules, indexes |
| 5 | [05-api.md](05-api.md) | REST endpoints, envelope, errors, rate limits |
| 6 | [06-workflows.md](06-workflows.md) | Customer / admin / optometrist / supplier workflows, order state machine |
| 7 | [07-auth-permissions.md](07-auth-permissions.md) | Authentication, sessions, CSRF, roles, record-level permissions |
| 8 | [08-compliance.md](08-compliance.md) | Indian regulatory checklist (review with counsel before launch) |
| 9 | [09-roadmap.md](09-roadmap.md) | 13 phases with deliverables and exit criteria |
| — | [setup.md](setup.md) | New machine setup: prerequisites, non-git files, bench gotchas, verification |

## Decisions taken in this plan (deviations / additions to the brief)

| Decision | Reason |
|----------|--------|
| Added DocTypes: **Product Variant**, **Warehouse**, **Wishlist Item**, **Lens Commerce Settings**, **FAQ**, **Contact Enquiry**, child tables (Product Image, Lens Parameter Option, Cart Item, Sales Order Item, Purchase Order Item, Fulfilment Item, Shipment Tracking Event, Return Request Item) | Stock, pricing and Rx matching must happen at SKU level (power + BC + DIA ...). A box of -2.75 is not interchangeable with -3.00. Two fulfilment methods need a "business warehouse" concept. |
| **Order status = custom server-side state machine**, not Frappe Workflow | Most order transitions are system-driven (payment, PO confirm, courier webhook). Frappe Workflow is built for human approval chains and fights programmatic changes. Frappe Workflow **is** used for Prescription Verification, Return Request, Review moderation. |
| **Browser never calls Frappe directly.** Next.js route handlers act as a BFF proxy, allowlisting `lens_commerce.api.v1.*` | Hides Frappe, httpOnly session cookie on storefront domain, no CORS, single place for rate limiting and CSRF. |
| Customers blocked from `/api/resource/*` | Customers use only curated whitelisted methods. DocType perms still set as defence-in-depth. |
| Guest cart lives in browser (Zustand persisted); server cart only for logged-in users; merged at login | Frappe guests share one `Guest` user; server-side guest carts add complexity for little gain. |
| Stock allocation = FEFO with minimum remaining shelf life, row-locked (`SELECT ... FOR UPDATE`) | Prevents expired/near-expiry allocation and overselling under concurrency. |
| Module names `Customer Accounts` and `Lens Payments` instead of `Accounts` / `Payments` | Avoid Module Def collisions with ERPNext `Accounts` and the Frappe `payments` app (likely needed for Razorpay later). |

## Implementation notes (Phase 2)

- 44 DocTypes live (43 + Lens Commerce Settings). Extra child tables vs plan: Coupon Brand / Coupon Category / Coupon Product, Supplier Portal User.
- Review.rating is `Int` 1–5 (Frappe `Rating` stores 0–1 fractions).
- Product Variant parameter uniqueness is enforced in the controller only; the columns are nullable and MariaDB unique indexes ignore NULLs. Other composite uniques also have DB constraints.
- Seeds (install/migrate, idempotent): 125 Lens Powers, 3 warehouses, category tree under "All Categories".
- Status fields are guarded: Sales Order status changes need `flags.status_transition`; Stock Batch/Inventory quantities need `flags.from_stock_ledger`.
- When editing DocType JSON by hand, bump `modified`, or `bench migrate` skips the DocType.

## Implementation notes (Phase 5 storefront)

- Next.js 16.4.6 (App Router, Turbopack), React 19, Tailwind v4, shadcn/ui (Radix base), TanStack Query, Zustand. Versions pinned exactly.
- Next 16 renames middleware to `src/proxy.ts`; route `params`/`searchParams` are Promises; `revalidateTag(tag, "max")`.
- BFF: `/api/frappe/[...path]` forwards only `lens_commerce.api.v1.*` (not `admin`, `webhooks`, `system`, or auth login/logout/register), checks Origin on writes, injects `sid` + `X-Frappe-CSRF-Token` from httpOnly cookies, and converts Frappe's `sid=Guest` reset into a 401 that clears cookies.
- `/api/auth/[action]` owns the session cookies (`lc_sid`, `lc_csrf` httpOnly; `lc_auth` readable UI hint).
- Catalogue pages are server-rendered with ISR (5 min) and tag revalidation from Frappe; account pages are dynamic and use the session server-side.
- Cart is local (Zustand + localStorage) until the server cart and checkout land in Phase 6; `/checkout` is a placeholder.
- Product images: `/files/*` is rewritten to Frappe in dev; in production Nginx serves Frappe's public files.
- shadcn's Nova preset imports `cn` from a third-party `cn` package; replaced with the standard local `clsx` + `tailwind-merge` helper.

## Owner decisions (2026-12-08)

1. **Frappe v16.**
2. **Own-inventory reseller.** No marketplace, no TCS. Suppliers only fulfil our POs.
3. **Rx policy configurable**, default `All Lens Orders` (`rx_required_mode` in Lens Commerce Settings).
4. **DocType names as in brief** (`Supplier`, `Sales Order`, ...). ERPNext will never be installed on this site.
