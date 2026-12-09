# 5. REST API

## 5.1 Conventions

- Base (Frappe): `POST|GET /api/method/lens_commerce.api.v1.<module>.<fn>`
- Browser calls the Next.js proxy: `/api/frappe/lens_commerce.api.v1.<module>.<fn>` — proxy rejects any path not starting with `lens_commerce.api.v1.` and any `webhooks.*` / `admin.*` path.
- GET for reads, POST for mutations (Frappe enforces `methods=[...]` on `@frappe.whitelist`).
- JSON body, `snake_case`.
- Response (inside Frappe's `message`): `{ "data": ..., "meta": { "page": 1, "page_size": 24, "total": 312 } }`
- Errors: Frappe exception → HTTP status. Custom exceptions in `exceptions.py`:

| Exception | HTTP | Example |
|---|---|---|
| `ValidationError` | 417 → normalised to 422 by proxy | invalid pincode |
| `AuthenticationError` | 401 | session expired |
| `PermissionError` | 403 | not your order |
| `DoesNotExistError` | 404 | unknown slug |
| `OutOfStockError` | 409 | variant unavailable |
| `InvalidTransitionError` | 409 | cancel a shipped order |
| `RateLimitExceeded` | 429 | too many OTPs |

Proxy normalises to `{ error: { code, message, fields? } }`.

- Pagination: `page`, `page_size` (max 60). Sorting: `sort` enum (never raw SQL).
- Access column: **G** guest, **C** customer, **S** supplier user, **A** staff role (listed).

## 5.2 Endpoints

### auth
| Method | Endpoint | Access | Rate limit | Purpose |
|---|---|---|---|---|
| POST | `auth.register` | G | 5/h/IP | name, email, mobile, password, DOB, consent → User + Customer Profile; verification email |
| POST | `auth.login` | G | 10/15min/IP+user | wraps Frappe login; returns profile + csrf_token (Next stores cookies) |
| POST | `auth.logout` | C | – | |
| GET | `auth.me` | C | – | profile, roles, cart count |
| POST | `auth.send_otp` / `auth.verify_otp` | G | 3/10min/mobile | mobile OTP login (Phase 3b, needs DLT SMS) |
| POST | `auth.forgot_password` / `auth.reset_password` | G | 3/h | token email |
| POST | `auth.change_password` | C | 5/h | |

### catalog
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `catalog.list_products` | G | filters: `category, brand[], lens_type[], replacement_schedule[], price_min, price_max, sph, cyl, add, bc[], dia[], in_stock, q, sort(popular,price_asc,price_desc,newest,rating), page` |
| GET | `catalog.get_facets` | G | counts for filter sidebar given current filters |
| GET | `catalog.get_product` | G | `slug` → product, images, spec, parameter options, price, rating, Legal Metrology declarations, related products |
| GET | `catalog.get_variant_options` | G | `slug` → distinct SPH/CYL/AXIS/ADD/BC/DIA/colour across active variants |
| GET | `catalog.resolve_variant` | G | `slug, sph, cyl, axis, add, bc, dia, color` → `{variant, sku, mrp, price, in_stock, eta_days, max_qty}`; 404 if the combination does not exist (120/min) |
| GET | `catalog.list_brands` / `catalog.get_brand` | G | |
| GET | `catalog.list_categories` | G | tree |
| GET | `catalog.search_suggest` | G | `q` (30/min/IP) |
| GET | `catalog.home` | G | featured, bestsellers, brands, banners |

Availability rule: a variant is in stock when a sellable, active warehouse holds `available_qty > 0`, or an active supplier with a valid medical-device licence lists it (or the whole product) as In Stock/Limited. ETA = 3 days from own stock, else supplier lead time + 3 days.

### reviews / wishlist
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `reviews.list_reviews` | G | `slug, page` approved only; author shown as first name + initial; rating distribution in meta |
| POST | `reviews.create_review` | C | verified purchase only; 5/day |
| GET | `reviews.my_reviews` | C | |
| GET | `wishlist.get` | C | |
| POST | `wishlist.add` / `wishlist.remove` | C | `slug` |

### account
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET/POST | `account.get_profile` / `account.update_profile` | C | |
| GET | `account.list_addresses` | C | |
| POST | `account.add_address` / `update_address` / `delete_address` / `set_default_address` | C | |
| POST | `account.update_consent` | C | marketing consent toggle |
| POST | `account.export_my_data` | C | DPDP access request → emailed archive (1/day) |
| POST | `account.request_erasure` | C | DPDP erasure → staff queue |

### prescriptions
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `prescriptions.list` / `prescriptions.get` | C | own only |
| POST | `prescriptions.create` | C | multipart: values + file (≤5MB, pdf/jpg/png) 10/day |
| POST | `prescriptions.update` / `prescriptions.delete` | C | Draft/Rejected only |
| POST | `prescriptions.submit` | C | Draft → Submitted (creates verification) |
| GET | `prescriptions.download` | C, Optometrist | streams private file; Audit Log `Download File` |

### cart
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `cart.get` | C | server-priced cart |
| POST | `cart.add_item` | C | `{product, right: {params, qty}?, left: {params, qty}?, prescription?}` or `{variant, qty}` for non-lens |
| POST | `cart.update_item` / `cart.remove_item` | C | by line / line_group |
| POST | `cart.apply_coupon` / `cart.remove_coupon` | C | 10/10min |
| POST | `cart.merge_guest_cart` | C | items from local store, after login |
| POST | `cart.attach_prescription` | C | |

### checkout
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `checkout.check_pincode` | G | serviceability, COD availability, ETA |
| POST | `checkout.get_summary` | C | address + payment method → totals (GST split, shipping, COD fee), Rx requirement |
| POST | `checkout.place_order` | C | `{shipping_address, billing_address, payment_method, prescription?, idempotency_key}` → order; 5/min |

### orders
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `orders.list` | C | paginated |
| GET | `orders.get` | C | lines, totals, fulfilments (customer-safe view) |
| GET | `orders.track` | C | status history + shipments + tracking events |
| POST | `orders.cancel` | C | allowed before `Dispatched` |
| GET | `orders.download_invoice` | C | PDF (Frappe print format) |

### payments
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `payments.initiate` | C | (future) creates gateway order; returns checkout payload |
| POST | `payments.verify` | C | (future) client callback; server verifies signature |
| POST | `webhooks.payment` | G (sig) | (future) Razorpay/Cashfree webhook, HMAC verified, idempotent |

### returns
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `returns.eligibility` | C | `order` → returnable items/qty |
| POST | `returns.create` | C | items, reason, photos |
| GET | `returns.list` / `returns.get` | C | |

### content
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `content.list_faqs` | G | |
| POST | `content.submit_enquiry` | G | 3/h/IP + captcha token |

### supplier (role Supplier User, scoped by User Permission on Supplier)
| Method | Endpoint | Purpose |
|---|---|---|
| GET | `supplier.list_purchase_orders` | own POs, filter by status |
| GET | `supplier.get_purchase_order` | customer address only if Drop Ship |
| POST | `supplier.confirm_purchase_order` | per-line confirmed_qty, supplier_reference, expected_dispatch_date |
| POST | `supplier.reject_purchase_order` | reason → router reassigns |
| POST | `supplier.add_dispatch` | carrier, tracking_number, lines with batch_no/mfg/expiry (expiry validated vs min shelf life); idempotency_key |
| POST | `supplier.update_availability` | bulk rows: variant/supplier_sku, available_qty, status, cost |

### admin (Desk buttons; role-checked)
| Method | Endpoint | Roles | Purpose |
|---|---|---|---|
| POST | `admin.transition_order` | Order Manager | `order, to_status, reason` |
| POST | `admin.route_order` | Order Manager | auto-split into fulfilments (preview + commit) |
| POST | `admin.override_fulfilment` | Order Manager | change supplier/method before PO |
| POST | `admin.create_purchase_orders` | Order Manager, Purchase Manager | from fulfilments |
| POST | `admin.receive_purchase_order` | Inventory Manager | lines + batch/expiry → Stock Batch + Receipt movements |
| POST | `admin.adjust_stock` | Inventory Manager | reason required |
| POST | `admin.create_shipment` / `admin.update_shipment_status` | Order Manager | |
| POST | `admin.process_refund` | Finance | |

## 5.3 Implementation pattern

```python
# lens_commerce/api/v1/cart.py
import frappe
from frappe.rate_limiter import rate_limit
from lens_commerce.api.utils import api_response, require_customer
from lens_commerce.services import cart_service

@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def add_item(product: str, right: dict | None = None, left: dict | None = None,
             variant: str | None = None, qty: int | None = None, prescription: str | None = None):
    customer = require_customer()
    cart = cart_service.add_item(customer, product=product, right=right, left=left,
                                 variant=variant, qty=qty, prescription=prescription)
    return api_response(cart_service.serialize(cart))
```

Frappe type-annotation validation (v15+) rejects wrong types; services do semantic validation.
