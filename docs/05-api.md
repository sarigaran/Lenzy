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
| POST | `account.add_address` / `update_address` / `delete_address` / `set_default_address` | C | delete is a soft delete (orders keep the snapshot); default address also becomes the profile's default shipping/billing |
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

Phase 7 implementation notes (`services/prescriptions.py`, `rx_files.py`, `rx_verification.py`):
- `create`/`update` take multipart form fields (`patient_name`, `relation`, `prescription_type`, `prescription_date`, `expiry_date`, `prescriber_*`, `clinic_name`, `od_*`/`os_*`) plus optional `file`; `create` also takes `submit=1` and `order` (attach to a Prescription Pending order). The BFF forwards multipart only to these two methods (≤ 6 MB).
- Files: extension must match magic bytes (PDF/JPG/PNG), ≤ 5 MB, PDFs must parse and contain no JavaScript; stored private with random names (`rx-<hex>.<ext>`). Unauthorised download attempts are logged as `Permission Denied`.
- Customer view adds `needs_info` + `review_note` (optometrist message), `can_edit/can_submit/can_delete`, `usable`. Needs Info returns the Rx to Draft; Reject sets Rejected. Delete hides (is_active=0) prescriptions used by orders.
- Optometrist actions (Desk, `admin.*`, Optometrist/Lens Admin/System Manager): `start_rx_review`, `decide_rx_verification(decision: Approved|Needs Info|Rejected, notes, checklist)`, `rx_match_report` (order lines vs Rx: SPH/CYL/AXIS/ADD errors, BC/DIA warnings). Approving a mismatched order needs notes; spectacle Rx cannot be approved.
- `rx_verification.sync_order` reconciles the order Rx states (Prescription Pending → Under Review → Approved → Processing) after every Rx event; an approved, unexpired Rx that matches the order skips verification. Daily job expires approved Rx past `expiry_date`.

### cart
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `cart.get` | C | server-priced cart |
| POST | `cart.add_item` | C | `{slug, right: {params, qty}?, left: {params, qty}?, prescription?}` or `{slug, variant, qty}` for non-lens |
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

Phase 6 implementation notes:
- **Pricing** (`services/pricing.py`) is the only source of totals. Prices are GST-inclusive; coupon discount is spread pro-rata over eligible lines; shipping + COD fee are taxed at the highest line GST rate (composite supply). Place of supply = shipping address state: same as `seller_state` → CGST+SGST, else IGST. Cart view has no address, so no split.
- **Rx modes** (`services/rx_policy.py`): All Lens Orders → every contact lens; Toric & Multifocal Only → those lens types; Optional → never. Without an approved, unexpired Rx the order goes to `Prescription Pending` (stock stays reserved).
- **place_order** locks the customer's Active cart row, re-prices strictly (coupon row locked), inserts + submits the Sales Order, reserves own stock FEFO under `SELECT … FOR UPDATE` (`services/allocation.py`), and rolls back with `OutOfStockError` (409) if a line is neither reservable nor supplier-fulfillable. `idempotency_key` is stored as a customer-scoped hash (unique). Lock conflicts (MariaDB 1213/1020) are retried up to 3 times in a fresh transaction. COD creates a submitted Payment Record (status Pending); order `payment_status` = Pending.
- **Serviceability**: no courier integration yet; any valid Indian pincode is serviceable (Phase 11).
- Only COD is accepted; `Prepaid` waits for the payment gateway phase.

### orders
| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| GET | `orders.list` | C | paginated |
| GET | `orders.get` | C | lines, totals, fulfilments (customer-safe view) |
| POST | `orders.attach_prescription` | C | `{order, prescription}`; order must be Prescription Pending → queues verification |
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

Phase 8 implementation notes (`services/purchasing.py`):
- Scope: Supplier Users act only for suppliers whose `portal_users` lists them (else 404); Purchase Manager / Lens Admin / System Manager may act for any supplier. Customers and other staff get 403. The storefront BFF blocks the `supplier` module.
- Supplier choice (`candidates`): active supplier with a valid licence, listing active and In Stock (or Limited with enough `available_qty`); variant listing before whole-product listing, then priority (1 first, blank last), cost, lead time. Direct Supplier Ship (Drop Ship PO) only if settings allow it and both supplier and listing support it; otherwise Via Warehouse (Back-to-Back PO to the first business warehouse).
- `confirm_purchase_order(po, lines=[{item, confirmed_qty}]?, supplier_reference, expected_dispatch_date)`: no lines = confirm all. Unconfirmed qty is re-routed to the next supplier (the confirming supplier is excluded for those lines).
- `reject_purchase_order(po, reason)`: Sent POs only; fulfilment cancelled, lines re-routed; with no supplier left, a Comment is added on the Sales Order.
- `add_dispatch(po, carrier, tracking_number, lines=[{item, qty, batch_no, manufacturing_date, expiry_date}], idempotency_key)`: expiry must be ≥ today + `min_shelf_life_days`; creates a Shipment (Supplier to Customer / Supplier to Warehouse); the same key returns the same shipment.
- `update_availability(rows, supplier?)`: rows match by `id`, `product_variant` or `supplier_sku`; per-row errors are returned. In Desk, supplier users may change only availability, qty, cost, lead time, MOQ and SKU, and cannot edit submitted POs except through these actions.
- Order cancel cancels open POs/fulfilments and emails the suppliers. Hourly job emails Purchase Managers about POs still Sent 24 h after creation.

### admin (Desk buttons; role-checked)
| Method | Endpoint | Roles | Purpose |
|---|---|---|---|
| POST | `admin.transition_order` | Order Manager | `order, to_status, reason` |
| POST | `admin.route_order` | Order Manager | auto-split into fulfilments (preview + commit) |
| POST | `admin.override_fulfilment` | Order Manager | change supplier/method before PO |
| POST | `admin.create_purchase_orders` | Order Manager, Purchase Manager | POs for lines own stock does not cover (Sales Order button "Create Purchase Orders") |
| GET | `admin.supplier_options` | Order Manager, Purchase Manager | uncovered lines with ranked suppliers |
| POST | `admin.receive_purchase_order` | Inventory Manager | lines + batch/expiry → Stock Batch + Receipt movements |
| POST | `admin.adjust_stock` | Inventory Manager | `{stock_batch, adjustment: Count Gain|Count Loss|Damage, qty, reason}` |
| POST | `admin.rebuild_inventory` | Inventory Manager | recompute Inventory cache from Stock Batches |
| GET | `admin.check_stock_ledger` | Inventory Manager, Auditor, Finance | batches whose buckets disagree with the ledger |

Phase 9 implementation notes (`services/inventory.py`, `services/allocation.py`):
- Receiving: Back-to-Back and Stock Replenishment POs only (replenishment may be received while still Sent). Batch details default to the supplier's dispatch entry; stock expiring before today + `min_shelf_life_days` is refused; `damaged_qty` goes straight to Damaged. The same lot received again tops up its batch. Back-to-Back goods are reserved to their order line (item Reserved); a fully received PO marks its fulfilment Received at Warehouse and the inbound shipment Delivered.
- Adjustments: Count Gain/Loss change `received_qty` together with an External ↔ Available Adjustment movement; Damage moves Available → Damaged. A reason is required.
- Daily `expire_batches`: reservations on expired batches move to valid stock (FEFO) or are released with a note on the order; reservations on short-dated batches move only when longer-dated stock exists; expired available stock is written off; batch statuses are refreshed. Weekly `ledger_check_job` repairs the Inventory cache and logs ledger mismatches.
- Invariant (tested with random operation sequences): received = available + reserved + sold + expired + damaged + returned, and every bucket equals its ledger sum.
- Stock Replenishment dispatch (supplier) records courier details on the PO; no Shipment is created without a customer order.

**As built (Phase 10, orders & fulfilment):**
- Router (`services/fulfilment.route_order`): tops up reservations from stock that arrived since checkout, turns own-stock reservations into From Stock fulfilments (one per warehouse), then raises supplier POs for the rest. Runs as a background job after the order reaches Processing; a 10-minute cron sweeps orders that were never routed.
- Order status is recomputed from fulfilments and customer-bound shipments (least advanced fulfilment) after every PO, dispatch, receipt, pack/ship and courier update; it only moves forward, except Purchase Order Created -> Supplier Assigned after a rejection.
- Delivery sells each fulfilment's reserved stock; order Delivered captures the COD payment and marks the order Paid.
- `orders.cancel` (customer): any cancellable status until something is packed or shipped. `orders.get` adds `shipments` (carrier, tracking, events, item ids; no supplier or warehouse).
- `supplier.update_shipment`: supplier tracking updates on its own drop-ship shipments.
- Customer emails: one per order per request (placed, prescription needed, prescription verified, confirmed, dispatched with tracking, delivered, cancelled), queued before commit. SMS waits for an SMS gateway.
- Desk document Cancel on Sales Order is blocked; use Change Status -> Cancelled.

**As built (Phase 11, shipments & returns):**
- `returns.create` (customer, 10/hour): items `[{item, qty, condition?}]`, reason, optional description; only for delivered orders inside `return_window_days` (Settings, default 7) and never more than bought minus already returned or requested. The order moves to Return Requested. `orders.get` adds `can_return`, `return_window_until`, `returnable` and `returns` (status, pickup tracking, refund; no inspection notes).
- Staff (`admin.*`): `approve_return`, `reject_return` (reason shown to the customer; order back to Delivered without re-delivering), `schedule_return_pickup` (Customer to Warehouse shipment), `receive_return` and `inspect_return` (Order or Inventory Manager), `create_refund` (Order Manager / Finance), `process_refund` and `fail_refund` (Finance; bank transfers need a UTR, gateway refunds an id).
- Quarantine: received units move Sold -> Returned on the batch they were sold from (`returned_qty` is the quarantine bucket; never allocated). Inspection: accepted sealed in-date units -> Available, other accepted units -> Damaged, units not accepted stay Returned. Supplier-shipped units are booked under the supplier's lot in the quarantine warehouse and stay there.
- Refunds: never above the payment's refundable balance (Refund Record) nor the accepted items' value (the COD fee is not refunded). Processing updates the payment (Partially Refunded / Refunded), the order's payment status, closes the return and moves the order Returned -> Refunded. A cancelled order with a captured payment gets a pending refund automatically.
- Tracking: late courier scans (older than the newest event) are added to the timeline in time order without moving the shipment status back. The storefront order page shows each parcel's tracking history.
| POST | `admin.adjust_stock` | Inventory Manager | reason required |
| POST | `admin.route_order` | Order Manager | own stock first, then suppliers; safe to repeat |
| POST | `admin.pack_fulfilment` / `admin.ship_fulfilment` | Order / Inventory Manager | ship needs idempotency_key |
| POST | `admin.update_shipment` | Order / Inventory Manager | courier status + tracking event |
| POST | `admin.set_order_status` | Order Manager (force: Lens Admin + reason) | map + guards unless forced |
| GET | `admin.order_transitions` / POST `admin.recompute_order_status` | Order Manager | |
| POST | `admin.process_refund` / `admin.fail_refund` | Finance | UTR or gateway id required |
| POST | `admin.approve_return` / `reject_return` / `schedule_return_pickup` / `receive_return` / `inspect_return` / `create_refund` | Order Manager (receive/inspect: Inventory Manager too) | |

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
