# 3. DocType Design

Conventions
- `R` = reqd, `U` = unique, `RO` = read_only (service-written), `P1` = permlevel 1 (restricted roles).
- Composite uniques enforced in `validate()` **and** DB index via `on_doctype_update()` → `frappe.db.add_unique(...)`.
- `track_changes = 1` on all masters and transactional DocTypes (Frappe Version log) in addition to Audit Log.
- Money fields: `Currency` (INR). Powers: `Float` precision 2. Dates: `Date`, timestamps `Datetime` (IST).
- (S) = submittable. (C) = child table (`istable`). (Single) = settings.

---

## Lens Core

### Lens Commerce Settings (Single)
| Field | Type | Notes |
|---|---|---|
| seller_legal_name, seller_gstin, seller_state, seller_address | Data/Select/Text | GST place-of-supply logic |
| grievance_officer_name / email / phone | Data | E-Commerce Rules display |
| min_shelf_life_days | Int | default 180; batches expiring sooner never allocated |
| rx_validity_months | Int | default 12 |
| rx_required_mode | Select | All Lens Orders / Toric & Multifocal Only / Optional |
| free_shipping_threshold, default_shipping_charge | Currency | |
| cod_enabled, cod_max_order_value, cod_charge | Check/Currency | |
| return_window_days | Int | default 7 |
| reservation_timeout_minutes | Int | default 30 (prepaid unpaid) |
| allow_direct_supplier_shipping | Check | global switch |
| active_payment_gateway | Select | Manual / Razorpay / Cashfree |
| min_customer_age | Int | default 18 (DPDP children's data) |
| storefront_revalidate_url, revalidate_secret | Data/Password | |

### Audit Log
Insert-only. Naming: hash. Fields: `timestamp` R, `user` Link User, `ip_address`, `user_agent`, `request_id`, `action` Select (Create, Update, Delete, Submit, Cancel, Status Change, Login, Login Failed, Logout, View Sensitive, Download File, Permission Denied, Export), `reference_doctype` Link DocType, `reference_name` Dynamic Link, `changes` JSON (sensitive values masked), `remarks`.
Controller: `on_update`/`on_trash` → throw unless new. Perms: Auditor + Lens Admin read; nobody write/delete.

### Coupon
`code` R U (uppercased, `[A-Z0-9-]{4,20}`), `description`, `discount_type` Select (Percentage, Fixed Amount, Free Shipping), `discount_value`, `max_discount_amount`, `min_order_value`, `valid_from`, `valid_to`, `usage_limit_total`, `usage_limit_per_customer`, `used_count` RO, `first_order_only` Check, `applicable_brands` / `applicable_categories` / `applicable_products` (Table MultiSelect), `is_active`.
Validate: valid_to ≥ valid_from; percentage ≤ 100. Usage count = submitted, non-cancelled Sales Orders with coupon (recomputed in service).

### FAQ
`question` R, `answer` Text Editor, `category` Select, `sort_order`, `is_published`.

### Contact Enquiry
`name1`, `email`, `mobile`, `subject`, `message`, `status` (Open, Replied, Closed), `ip_address`. Created via rate-limited guest API.

---

## Customer Accounts

### Customer Profile — `CUST-.#####`
| Field | Type | Notes |
|---|---|---|
| user | Link User R U | Website User, role Customer |
| full_name | Data R | |
| email | Data RO | fetched from user |
| mobile | Data R U | `^[6-9]\d{9}$` |
| date_of_birth | Date | age ≥ min_customer_age |
| gender | Select | optional |
| default_shipping_address, default_billing_address | Link Customer Address | must belong to this customer |
| privacy_consent_version, privacy_consent_at | Data/Datetime R | DPDP consent record |
| marketing_consent, marketing_consent_at | Check/Datetime | separate from privacy consent |
| is_blocked | Check P1 | |
| erasure_requested_on | Datetime RO | |

Controller: validate mobile/DOB/address ownership; `on_trash` blocked (use anonymise service).
Hooks: created by `auth.register`; `User.on_update` keeps email in sync.

### Customer Address
`customer` Link Customer Profile R, `label` (Home/Work/Other), `full_name` R, `phone` R, `address_line1` R, `address_line2`, `landmark`, `city` R, `state` Select (36 states/UTs) R, `pincode` R (`^[1-9]\d{5}$`), `country` default India RO, `address_type` (Shipping, Billing, Both), `is_default`, `gstin` (format + state code check), `is_deleted` (soft delete — referenced by orders).

### Wishlist Item
`customer` R, `product` R, `added_on`. Unique (customer, product).

---

## Product Catalog

### Brand
`brand_name` R U, `slug` R U, `logo` Attach Image, `description`, `manufacturer_name`, `country_of_origin`, `is_active`, `sort_order`.

### Product Category (tree, `is_tree`)
`category_name` R, `slug` R U, `parent_product_category`, `is_group`, `image`, `description`, `is_active`, `sort_order`.
Seed: Daily Disposable, Bi-weekly, Monthly, Toric, Multifocal, Coloured, Solutions & Care, Accessories.

### Product — `slug` as name? No: naming `PRD-.#####`, `slug` U
| Field | Type | Notes |
|---|---|---|
| product_name | Data R | |
| slug | Data R U | kebab-case, auto from name |
| brand | Link Brand R | |
| category | Link Product Category R | leaf only |
| product_type | Select R | Contact Lens, Lens Solution, Accessory |
| lens_type | Select | Spherical, Toric, Multifocal, Coloured, Plano Cosmetic (dep: Contact Lens) |
| replacement_schedule | Select | Daily, Bi-weekly, Monthly, Quarterly, Yearly |
| pack_size | Int | lenses/box (or ml for solution) |
| mrp | Currency R | incl. taxes |
| selling_price | Currency R | ≤ mrp |
| gst_rate | Percent R | |
| hsn_code | Data R | |
| requires_prescription | Check | default from category/type |
| images | Table Product Image | |
| short_description, description | Small Text / Text Editor | |
| lens_specification | Link Lens Specification RO | |
| manufacturer_name, manufacturer_address, importer_name, importer_address | Data/Text | Legal Metrology |
| device_license_no | Data | CDSCO import / manufacturing licence no. |
| country_of_origin | Data R | |
| is_published, is_featured | Check | publish blocked unless images, spec (lens) and ≥1 active variant |
| avg_rating, review_count | Float/Int RO | |
| seo_title, seo_description | Data | |

Controller: price ≤ MRP; publish guard; `on_update` → enqueue storefront revalidation.

### Product Image (C)
`image` Attach Image R, `alt_text`, `is_primary`, `sort_order`.

### Lens Specification — `LSPEC-.#####`
`product` Link R U, `material`, `water_content_pct`, `dk_t`, `center_thickness_mm`, `wear_modality` (Daily Wear, Extended Wear), `uv_protection` Check, `tint`, `sph_min`, `sph_max`, `sph_step` (0.25), `sph_step_change_at` (e.g. ±6.00 → 0.50 steps), `parameter_options` Table Lens Parameter Option.
Button "Generate Variants" → creates Product Variant matrix (SPH range × BC × DIA × CYL × AXIS × ADD × colour), skipping existing.

### Lens Parameter Option (C)
`parameter` Select (BC, DIA, CYL, AXIS, ADD, COLOR) R, `value` Data R.

### Lens Power — master
`power_type` Select (SPH, CYL, ADD) R, `value` Float R, `display_value` (signed "-2.75"), `sort_order`, `is_active`. Unique (power_type, value). Seed: SPH -20.00…+10.00, CYL -0.75…-2.75, ADD +0.75…+2.50 (Low/Med/High also mapped).
Axis is Int 10–180 step 10 (no master).

### Product Variant — `VAR-.######`
| Field | Type | Notes |
|---|---|---|
| product | Link Product R | |
| sku | Data R U | `{brand}-{product}-{sph}-{bc}-{dia}...` |
| sph | Link Lens Power (SPH) | |
| cyl | Link Lens Power (CYL) | toric |
| axis | Int | toric, 10–180 |
| add_power | Link Lens Power (ADD) | multifocal |
| base_curve | Float | must exist in spec BC options |
| diameter | Float | must exist in spec DIA options |
| color | Data | coloured |
| mrp, selling_price | Currency | override; blank = product price |
| barcode | Data | |
| is_active | Check | |

Unique (product, sph, cyl, axis, add_power, base_curve, diameter, color).

### Review — `REV-.#####`, Workflow (Pending → Approved / Rejected)
`product` R, `customer` R, `sales_order` (verified purchase), `rating` Int 1–5 R, `title`, `body`, `workflow_state`, `moderated_by`, `moderation_note`.
Unique (customer, product). On approve → recompute product avg_rating/review_count.

---

## Suppliers

### Supplier — `SUP-.####`
`supplier_name` R, `supplier_code` R U, `contact_person`, `email` R, `phone`, `gstin`, `pan`, `address` Text, `state`, `medical_device_license_no` R, `license_valid_till` Date R, `supports_direct_shipping` Check, `default_lead_time_days`, `payment_terms`, `portal_users` Table MultiSelect (User), `is_active`, `rating` RO.
Validate: GSTIN/PAN format; POs blocked if licence expired (purchasing_service).

### Supplier Product — `SP-.######`
`supplier` R, `product` R, `product_variant` (blank = whole product), `supplier_sku`, `cost_price` R, `min_order_qty`, `lead_time_days`, `availability_status` (In Stock, Limited, Out of Stock, Discontinued), `available_qty`, `priority` Int (1 = preferred), `supports_direct_ship`, `last_synced_on` RO, `is_active`.
Unique (supplier, product, product_variant). Supplier portal users may edit availability fields only (permlevel split).

---

## Inventory

### Warehouse
`warehouse_name` R U, `warehouse_type` (Business, Supplier, Transit, Quarantine), `supplier` (if type Supplier), `address`, `state`, `is_active`. Seed: "Main Warehouse", "Quarantine", "Returns".

### Inventory — `INV-.######` (aggregate cache per SKU per warehouse)
`product_variant` R, `product` RO fetch, `warehouse` R, `available_qty` RO, `reserved_qty` RO, `sold_qty` RO, `reorder_level`, `last_movement_on` RO.
Unique (product_variant, warehouse). Quantities = Σ of active Stock Batches; `rebuild_inventory()` service can recompute.

### Stock Batch — `{batch_no}-{####}`
| Field | Type | Notes |
|---|---|---|
| batch_no | Data R | manufacturer lot |
| product_variant | Link R | |
| product | Link RO | fetch |
| supplier | Link Supplier R | source |
| warehouse | Link Warehouse R | |
| purchase_order | Link Purchase Order | receiving PO |
| manufacturing_date | Date R | |
| expiry_date | Date R | > manufacturing_date |
| received_qty | Int R | |
| available_qty, reserved_qty, sold_qty, expired_qty, damaged_qty | Int RO | |
| unit_cost | Currency | |
| status | Select RO | Active, Near Expiry, Expired, Quarantined, Depleted |

Unique (batch_no, product_variant, supplier). Invariant: received = available + reserved + sold + expired + damaged (+ returned adjustments). Quantities change **only** through `allocation.py` which writes Stock Movement in same transaction.

### Stock Movement — `SM-.YYYY.-.########` (insert-only ledger)
`posting_datetime` R, `movement_type` Select (Receipt, Reservation, Reservation Release, Sale, Customer Return, Supplier Return, Adjustment, Expiry Write-off, Damage Write-off, Transfer), `product_variant` R, `stock_batch` R, `warehouse` R, `qty` Int R (>0), `from_bucket` / `to_bucket` Select (External, Available, Reserved, Sold, Expired, Damaged), `reference_doctype`, `reference_name` Dynamic Link, `reference_row` (child row name, e.g. Sales Order Item), `remarks`, `posted_by` RO.
No update/delete for any role (controller guard + perms).

---

## Prescriptions

### Prescription — `RX-.YYYY.-.#####`
| Field | Type | Notes |
|---|---|---|
| customer | Link Customer Profile R | |
| patient_name | Data R | |
| relation | Select | Self, Spouse, Child, Parent, Other |
| prescription_type | Select R | Contact Lens, Spectacle (spectacle Rx flagged, cannot auto-approve) |
| prescription_date | Date R | ≤ today |
| expiry_date | Date | default date + rx_validity_months |
| prescriber_name, prescriber_registration_no, clinic_name | Data | |
| od_sph, od_cyl, od_axis, od_add, od_bc, od_dia | Float/Int | Right eye (OD) |
| os_sph, os_cyl, os_axis, os_add, os_bc, os_dia | Float/Int | Left eye (OS) |
| od_brand, os_brand | Data | brand recommended if stated |
| prescription_file | Attach (private) | PDF/JPG/PNG ≤ 5 MB, MIME sniffed |
| status | Select RO | Draft, Submitted, Under Review, Approved, Rejected, Expired |
| verified_by, verified_on | Link User / Datetime RO | |
| rejection_reason | Small Text | |
| is_active | Check | |

Validate: SPH/CYL/ADD in Lens Power master, CYL requires AXIS, axis 1–180, ≥1 eye filled. Approved Rx is locked (only status → Expired).
Perms: customer own (if_owner via permission hooks) read/create/write while Draft; Optometrist full; Support Agent none. Clinical fields P1-level visible only to Optometrist + owner via API.

### Prescription Verification — `RXV-.#####`, Workflow
`prescription` R, `sales_order`, `verifier` Link User, `workflow_state` (Pending, Under Review, Needs Info, Approved, Rejected), `method` (Document Review, Prescriber Call), checklist checks: `legible`, `within_validity`, `prescriber_details_present`, `values_match_order`, `notes`, `decided_on` RO.
Workflow transitions restricted to Optometrist. On Approved → Prescription.status Approved + order transition `Prescription Approved`. On Rejected/Needs Info → order back to `Prescription Pending`, customer notified.

---

## Shopping Cart

### Shopping Cart — `CART-.######`
`customer` R, `status` (Active, Converted, Abandoned) RO, `items` Table Cart Item, `coupon` Link Coupon, `subtotal`, `discount_amount`, `tax_amount`, `shipping_charge`, `grand_total` (all RO, recomputed on every save via pricing service), `last_activity_on`, `converted_order` Link Sales Order.
One Active cart per customer (validate).

### Cart Item (C)
`product` R, `product_variant` R, `line_group` Data (pairs L/R), `eye` Select (Right, Left, Both, N/A), `qty` Int R (1–20 boxes), `prescription` Link Prescription, `unit_price` RO, `amount` RO.

---

## Orders

### Sales Order (S) — `SO-.YYYY.-.#####`
| Field | Type | Notes |
|---|---|---|
| customer | Link Customer Profile R | |
| order_date | Datetime R | |
| status | Select RO, allow_on_submit | 15 workflow states (see 06-workflows.md) |
| payment_status | Select RO, allow_on_submit | Unpaid, Pending, Paid, Partially Refunded, Refunded |
| payment_method | Select R | COD, Prepaid (gateway), Bank Transfer |
| items | Table Sales Order Item | |
| prescription_required | Check RO | |
| prescription | Link Prescription, allow_on_submit | |
| shipping_address, billing_address | Link Customer Address | |
| shipping_address_snapshot, billing_address_snapshot | Small Text RO | immutable copy |
| place_of_supply_state | Data RO | |
| coupon | Link Coupon | |
| subtotal, discount_amount, taxable_amount, cgst_amount, sgst_amount, igst_amount, shipping_charge, cod_charge, grand_total | Currency RO | |
| fulfilment_method | Select RO | From Stock, Direct, Via Warehouse, Mixed |
| delivered_on | Datetime RO, allow_on_submit | return window anchor |
| cancellation_reason | Small Text, allow_on_submit | |
| idempotency_key | Data U | |
| customer_notes | Small Text | |
| internal_notes | Text P1, allow_on_submit | |

Controller: `validate` totals via pricing service (rejects client-sent totals); `before_submit` stock/Rx checks; `on_cancel` → state machine `Cancelled` (release stock, cancel POs). Status changes only via `order_state_machine.transition()`.

### Sales Order Item (C)
`product`, `product_variant` R, `sku`, `line_group`, `eye`, `qty` R, `mrp`, `unit_price`, `discount_amount`, `taxable_value`, `gst_rate`, `tax_amount`, `amount`, `prescription`, `fulfilment` Link (allow_on_submit), `assigned_supplier` (allow_on_submit), `item_status` (Pending, Reserved, Ordered, Dispatched, Delivered, Cancelled, Return Requested, Returned) allow_on_submit RO, `returned_qty` RO.

### Order Status History — `OSH-.########` (insert-only)
`sales_order` R, `from_status`, `to_status` R, `changed_by`, `changed_on`, `source` (Customer, Admin, System, Supplier, Scheduler, Webhook), `reason`.

---

## Purchasing

### Purchase Order (S) — `PO-.YYYY.-.#####`
| Field | Type | Notes |
|---|---|---|
| supplier | Link Supplier R | licence valid check |
| po_type | Select R | Drop Ship, Back-to-Back (to warehouse), Stock Replenishment |
| sales_order | Link | for Drop Ship / Back-to-Back |
| fulfilment | Link Fulfilment | |
| ship_to_type | Select R | Customer, Warehouse |
| ship_to_warehouse | Link Warehouse | if Warehouse |
| ship_to_address_snapshot | Small Text P1 | customer address only for Drop Ship |
| status | Select RO allow_on_submit | Draft, Sent, Confirmed, Partially Confirmed, Rejected, Dispatched, Partially Received, Received, Closed, Cancelled |
| supplier_reference, confirmed_on, expected_dispatch_date, rejection_reason | allow_on_submit | supplier-editable |
| items | Table Purchase Order Item | |
| total_cost | Currency RO | |

### Purchase Order Item (C)
`product_variant` R, `qty` R, `confirmed_qty`, `dispatched_qty`, `received_qty` (allow_on_submit), `unit_cost`, `amount`, `sales_order_item` (row name), `batch_no`, `manufacturing_date`, `expiry_date` (supplier fills on dispatch).

---

## Fulfilment

### Fulfilment — `FUL-.YYYY.-.#####`
`sales_order` R, `source_type` (Own Stock, Supplier), `supplier`, `warehouse`, `fulfilment_method` (From Stock, Direct Supplier Ship, Via Warehouse) R, `purchase_order` RO, `status` RO (Pending, PO Created, Confirmed, Dispatched by Supplier, Received at Warehouse, Packed, Shipped, Delivered, Cancelled), `items` Table Fulfilment Item.

### Fulfilment Item (C)
`sales_order_item` R, `product_variant` R, `qty` R, `stock_batch` (From Stock / after warehouse receipt), `expiry_date` RO.

---

## Shipments

### Shipment — `SHP-.YYYY.-.#####`
`fulfilment` R, `sales_order` R, `purchase_order`, `leg` Select (Supplier → Customer, Supplier → Warehouse, Warehouse → Customer, Customer → Warehouse), `carrier` R, `tracking_number` R, `tracking_url`, `dispatched_on`, `expected_delivery`, `delivered_on`, `status` (Created, Dispatched, In Transit, Out for Delivery, Delivered, Delivery Failed, RTO, Lost), `weight_grams`, `package_count`, `tracking_events` Table Shipment Tracking Event, `proof_of_delivery` Attach (private), `idempotency_key` U.

### Shipment Tracking Event (C)
`event_time` R, `status` R, `location`, `remarks`, `source` (Manual, Supplier, Courier Webhook).

---

## Lens Payments

### Payment Record (S) — `PAY-.YYYY.-.#####`
`sales_order` R, `customer` R, `amount` R, `currency` INR, `payment_method` (COD, UPI, Card, Net Banking, Wallet, Bank Transfer), `gateway` (Manual, Razorpay, Cashfree), `gateway_order_id`, `gateway_payment_id` U, `status` RO (Initiated, Pending, Authorized, Captured, Failed, Refunded, Partially Refunded, Cancelled), `paid_on`, `collected_by` (COD), `utr_reference`, `gateway_response` JSON P1 (no card data ever), `idempotency_key` U.
Sales Order `payment_status` recomputed from Payment + Refund records.

---

## Returns

### Return Request — `RET-.YYYY.-.#####`, Workflow
`sales_order` R, `customer` R, `items` Table Return Request Item, `reason_category` (Wrong Product, Wrong Power Delivered, Damaged in Transit, Near/Past Expiry, Defective, Other), `description`, `photos` (private attachments), `resolution` (Refund, Replacement), `workflow_state` (Requested, Approved, Rejected, Pickup Scheduled, Received, Inspected, Refund Initiated, Closed), `return_shipment` Link Shipment, `inspection_notes`, `rejection_reason`.
Validate: within return_window_days of delivered_on; qty ≤ delivered − returned; opened/used lenses not returnable (policy text). On Received+Inspected (accept) → stock to Quarantine/Returns warehouse via Stock Movement (Customer Return), never back to sellable without QC.

### Return Request Item (C)
`sales_order_item` R, `product_variant`, `qty` R, `condition` (Sealed, Opened, Damaged), `accepted_qty`.

### Refund Record (S) — `RFD-.YYYY.-.#####`
`sales_order` R, `return_request`, `payment_record` R, `amount` R (≤ refundable balance), `refund_method` (Original Method, Bank Transfer, Store Credit), `status` RO (Pending, Processed, Failed), `gateway_refund_id`, `utr_reference`, `processed_on`, `reason`.
On submit+Processed → recompute payment_status; order → Refunded when fully refunded.
