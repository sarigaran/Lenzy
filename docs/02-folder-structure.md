# 2. Folder Structure

## 2.1 Repository

```
lense/
├── docs/                         planning + ADRs
├── backend/
│   └── lens_commerce/            Frappe app source (installed into bench via `bench get-app ./backend/lens_commerce`)
├── frontend/                     Next.js storefront
├── deploy/
│   ├── nginx/                    storefront.conf, admin.conf, rate-limit zones
│   ├── systemd/                  nextjs.service
│   ├── scripts/                  bootstrap.sh, deploy.sh, backup.sh
│   └── env/                      *.example only (never real secrets)
├── frappe-bench/                 LOCAL DEV ONLY, gitignored (bench init output)
├── .gitignore
└── README.md
```

## 2.2 Frappe app — `backend/lens_commerce`

```
lens_commerce/
├── pyproject.toml
├── README.md
├── license.txt
└── lens_commerce/
    ├── __init__.py                       __version__
    ├── hooks.py                          doc_events, scheduler_events, permission hooks, fixtures, before_request
    ├── modules.txt
    ├── patches.txt
    ├── install.py                        after_install: roles, settings defaults, Lens Power seed, warehouse seed
    ├── permissions.py                    permission_query_conditions / has_permission
    ├── tasks.py                          scheduler jobs
    ├── exceptions.py                     typed errors with http_status_code
    │
    ├── api/
    │   ├── __init__.py
    │   ├── utils.py                      envelope, pagination, @api_endpoint decorator, input schemas
    │   └── v1/
    │       ├── auth.py  catalog.py  account.py  prescriptions.py
    │       ├── cart.py  checkout.py  orders.py  payments.py
    │       ├── returns.py  reviews.py  wishlist.py  content.py
    │       ├── supplier.py               supplier portal actions
    │       ├── admin.py                  Desk actions (status transitions, routing, receiving)
    │       └── webhooks.py               payment / courier (guest, signature-verified)
    │
    ├── services/
    │   ├── pricing.py  tax.py  coupon.py  shipping.py
    │   ├── cart_service.py  order_service.py  order_state_machine.py
    │   ├── allocation.py                 FEFO reservation / release / consume
    │   ├── fulfilment_router.py          split order across stock + suppliers
    │   ├── purchasing_service.py  shipment_service.py
    │   ├── prescription_service.py       Rx ↔ order matching
    │   ├── payment_service.py  return_service.py
    │   ├── notification_service.py
    │   └── audit.py
    │
    ├── payments/gateways/
    │   ├── base.py                       PaymentGateway ABC
    │   ├── manual.py                     COD / bank transfer
    │   ├── razorpay.py                   stub (Phase later)
    │   └── cashfree.py                   stub
    │
    ├── fixtures/                         role.json, workflow*.json, custom_docperm.json, lens_power.json
    ├── templates/emails/                 order_confirmation.html, rx_rejected.html, po_to_supplier.html ...
    ├── public/js/                        shared Desk JS (status buttons)
    │
    ├── lens_core/doctype/                Lens Commerce Settings, Audit Log, Coupon, FAQ, Contact Enquiry
    ├── customer_accounts/doctype/        Customer Profile, Customer Address, Wishlist Item
    ├── product_catalog/doctype/          Brand, Product Category, Product, Product Image, Lens Specification,
    │                                     Lens Parameter Option, Lens Power, Product Variant, Review
    ├── suppliers/doctype/                Supplier, Supplier Product
    ├── inventory/doctype/                Warehouse, Inventory, Stock Batch, Stock Movement
    ├── prescriptions/doctype/            Prescription, Prescription Verification
    ├── shopping_cart/doctype/            Shopping Cart, Cart Item
    ├── orders/doctype/                   Sales Order, Sales Order Item, Order Status History
    ├── purchasing/doctype/               Purchase Order, Purchase Order Item
    ├── fulfilment/doctype/               Fulfilment, Fulfilment Item
    ├── shipments/doctype/                Shipment, Shipment Tracking Event
    ├── lens_payments/doctype/            Payment Record
    ├── returns/doctype/                  Return Request, Return Request Item, Refund Record
    ├── reports/report/                   sales_register, near_expiry_stock, supplier_performance, ...
    │
    └── tests/
        ├── factories.py                  test data builders
        └── test_*.py                     service-level integration tests
```

Each DocType folder: `<name>.json`, `<name>.py` (controller), `<name>.js` (Desk form), `test_<name>.py`.

`modules.txt`
```
Lens Core
Customer Accounts
Product Catalog
Suppliers
Inventory
Prescriptions
Shopping Cart
Orders
Purchasing
Fulfilment
Shipments
Lens Payments
Returns
Reports
```

## 2.3 Next.js — `frontend/`

```
frontend/
├── package.json  next.config.ts  tsconfig.json  tailwind.config.ts  components.json
├── .env.example                          FRAPPE_INTERNAL_URL, REVALIDATE_SECRET, NEXT_PUBLIC_SITE_URL
├── src/proxy.ts                          Next 16 name for middleware: protect /account/*, /checkout
└── src/
    ├── app/
    │   ├── layout.tsx  providers.tsx  globals.css  not-found.tsx  error.tsx
    │   ├── (shop)/
    │   │   ├── page.tsx                          Home
    │   │   ├── products/page.tsx                 listing + filters
    │   │   ├── products/[slug]/page.tsx          details + lens configurator
    │   │   ├── categories/[slug]/page.tsx
    │   │   ├── brands/page.tsx  brands/[slug]/page.tsx
    │   │   ├── cart/page.tsx
    │   │   ├── checkout/page.tsx
    │   │   ├── order-confirmation/[id]/page.tsx
    │   │   ├── wishlist/page.tsx
    │   │   ├── about/  contact/  faq/
    │   ├── (auth)/login/  register/  forgot-password/  reset-password/
    │   ├── account/
    │   │   ├── layout.tsx                        sidebar, auth guard
    │   │   ├── profile/  addresses/  prescriptions/  prescriptions/new/
    │   │   ├── orders/  orders/[id]/  orders/[id]/track/
    │   │   ├── returns/  reviews/
    │   └── api/
    │       ├── auth/[action]/route.ts            login | logout | register → sets httpOnly cookies
    │       ├── frappe/[...path]/route.ts         BFF proxy (allowlist)
    │       └── revalidate/route.ts               cache invalidation webhook
    ├── components/
    │   ├── ui/                                   shadcn/ui primitives
    │   ├── layout/                               Header, Footer, MegaMenu, MobileNav
    │   └── common/                               Price, RatingStars, EmptyState, Pagination, ImageGallery
    ├── features/
    │   ├── auth/  catalog/  product-detail/  lens-configurator/
    │   ├── cart/  checkout/  account/  addresses/  prescriptions/
    │   ├── orders/  returns/  reviews/  wishlist/
    │   │   (each: components/, hooks/ (TanStack Query hooks), api.ts, schemas.ts)
    ├── hooks/                                    useDebounce, useMediaQuery, useAuth
    ├── services/
    │   ├── frappe-client.ts                      browser → /api/frappe proxy, error normalisation
    │   ├── frappe-server.ts                      server → Frappe (RSC, route handlers)
    │   └── endpoints.ts                          typed method names
    ├── stores/
    │   ├── guest-cart-store.ts                   persisted (localStorage)
    │   ├── lens-config-store.ts                  configurator draft per product
    │   └── ui-store.ts                           cart drawer, mobile menu
    ├── types/                                    api.ts, catalog.ts, order.ts, prescription.ts ...
    └── lib/                                      utils.ts, format.ts (INR, dates IST), query-keys.ts,
                                                  validators.ts (zod: pincode, mobile, GSTIN), constants.ts
```

Extra libs: `react-hook-form` + `zod` (forms/validation), `lucide-react` (icons), `sonner` (toasts).
