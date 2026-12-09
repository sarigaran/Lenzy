# 1. System Architecture

## 1.1 Style

Modular monolith. One Frappe app (`lens_commerce`), one MariaDB database, one Redis set, one Next.js app.
Modules are Frappe modules (folders + Module Def). Cross-module calls go through `services/` functions, never by reaching into another module's DocType controller internals.

## 1.2 Runtime topology

```
                         Internet
                            │
                   ┌────────▼────────┐
                   │      Nginx      │  TLS, gzip, limit_req, security headers
                   └──┬───────────┬──┘
     www.lensshop.in  │           │  admin.lensshop.in (Desk, staff + suppliers; optional IP allowlist)
                      │           │
          ┌───────────▼───┐   ┌───▼──────────────────────────────┐
          │  Next.js 15   │   │  Frappe (gunicorn)               │
          │  (node, SSR)  │──▶│  lens_commerce app               │
          │  BFF proxy    │   │  /api/method/lens_commerce.api.* │
          └───────────────┘   │  /app (Desk)                     │
            private network   └───┬───────────┬──────────┬───────┘
                                  │           │          │
                         ┌────────▼──┐  ┌─────▼────┐ ┌───▼──────────────┐
                         │ MariaDB   │  │ Redis    │ │ Frappe workers   │
                         │ (InnoDB)  │  │ cache/   │ │ (short/default/  │
                         └───────────┘  │ queue/   │ │  long) +         │
                                        │ socketio │ │ scheduler        │
                                        └──────────┘ └──────────────────┘
                         Files: Frappe public/private files → S3 (ap-south-1) when enabled
```

- Next.js talks to Frappe over the private network (`FRAPPE_INTERNAL_URL=http://127.0.0.1:8000`). Frappe API is **not** exposed on the storefront domain.
- Only exceptions reachable from internet on Frappe: Desk (`admin.` subdomain) and future payment/courier webhooks (`/api/method/lens_commerce.api.v1.webhooks.*`, signature-verified).
- Public product images served via Nginx/S3/CDN. Private files (prescriptions, return photos, POD) only via permission-checked endpoints.

## 1.3 Request flows

**Catalog page (read, cacheable)**
```
Browser → Next.js Server Component → serverFetch(catalog.list_products) → Frappe
        ← HTML (ISR, revalidate 300s, tag "products")
Frappe Product on_update → enqueue → POST Next /api/revalidate (shared secret) → revalidateTag
```

**Authenticated mutation (add to cart)**
```
Browser (TanStack Query mutation) → POST /api/frappe/lens_commerce.api.v1.cart.add_item
  Next route handler: check Origin, read httpOnly lc_sid + lc_csrf cookies,
  allowlist path, forward with Cookie: sid=... and X-Frappe-CSRF-Token
→ Frappe: session auth → rate limit → whitelisted fn → service layer → DocTypes → MariaDB
← { data, meta }  → TanStack Query invalidates ["cart"]
```

**Order placement (transactional)**
```
checkout.place_order(idempotency_key)
  BEGIN (Frappe request = one DB transaction)
   1. Load cart, re-price server-side (never trust client prices)
   2. Validate coupon, pincode serviceability, Rx requirement
   3. Create Sales Order (+ items, address snapshot), submit
   4. Reserve stock FEFO with SELECT ... FOR UPDATE on Stock Batch rows (if own stock)
   5. Create Payment Record (COD: Pending; prepaid: Initiated)
   6. Initial status → Pending / Prescription Pending; Order Status History row
   7. Cart → Converted
  COMMIT
  enqueue: confirmation email/SMS, fulfilment routing (after_commit)
```

## 1.4 Layering inside `lens_commerce`

```
api/v1/*.py        thin: auth check, input parsing/validation, call service, shape response
services/*.py      business logic, transactions, cross-module orchestration
<module>/doctype/  DocType JSON + controller: field-level validation, invariants, lifecycle hooks
permissions.py     permission_query_conditions + has_permission
tasks.py           scheduler jobs
payments/gateways  gateway adapters (manual now; Razorpay/Cashfree later)
```

Rules:
- Controllers validate their own document (shape, ranges, required). Services enforce cross-document rules (stock, status transitions, pricing).
- Status fields (`status`, `payment_status`, quantities on Stock Batch/Inventory) are `read_only` in DocType JSON and only written by services.
- Every money calc in `Decimal`/`flt(..., 2)` via `services/pricing.py` and `services/tax.py`. Single source of truth for totals used by cart, checkout, order.

## 1.5 Background jobs & scheduler

| Job | Schedule / trigger | Queue |
|-----|--------------------|-------|
| Release stale reservations (unpaid prepaid orders > 30 min) | every 10 min | short |
| Mark expired batches, write-off movement | daily 00:30 IST | long |
| Near-expiry alert (batches < N days) | daily | default |
| Expire prescriptions past expiry_date | daily | default |
| Abandon carts (no activity > X days) | daily | default |
| PO confirmation SLA alert (supplier not confirmed in N hours) | hourly | default |
| Notifications (email/SMS/WhatsApp) | on events, `enqueue_after_commit=True` | short |
| Next.js revalidation webhook | on Product/Brand/Category update | short |
| Offsite backup to S3 | daily | long |

## 1.6 Key design decisions

1. **SKU-level variants.** Product = marketing entity (e.g. "Acuvue Oasys 1-Day, 30 pack"). Product Variant = sellable/stockable SKU (SPH, CYL, AXIS, ADD, BC, DIA, colour). Inventory, Supplier Product, cart and order lines all point to Product Variant.
2. **Left/right eye** = two lines sharing a `line_group` id with `eye = Right|Left`. Different powers, possibly different quantities. UI renders the pair as one block.
3. **Order splitting.** One Sales Order → N Fulfilments (one per source: own warehouse or a supplier). Each Fulfilment has method `From Stock | Direct Supplier Ship | Via Warehouse`, its own PO and Shipment(s). Order status is the aggregate of its fulfilments (the slowest one).
4. **Immutable ledgers.** Stock Movement, Order Status History, Audit Log are insert-only (controller blocks update/delete). Quantities on Stock Batch/Inventory are caches derived from movements and can be rebuilt.
5. **Snapshots.** Sales Order stores address text and item price/tax snapshot at order time so later master changes don't alter history.
6. **Payment-ready.** `PaymentGateway` interface with `ManualGateway` (COD / bank transfer). Razorpay/Cashfree become new adapters + webhook endpoint; no schema change.
7. **Idempotency.** `place_order`, payment webhooks and supplier dispatch accept an idempotency key (unique column) so retries don't duplicate.

## 1.7 Non-functional targets

| Area | Target |
|------|--------|
| Catalog TTFB | < 300 ms (ISR cached) |
| API p95 | < 500 ms for cart/checkout |
| Concurrency | No oversell under parallel checkout (row locks + tests) |
| Availability | Single server to start; DB + files backed up daily offsite; RPO 24h, RTO 4h |
| Scale path | Separate MariaDB host → read replica for reports → horizontal gunicorn/Next behind Nginx |
