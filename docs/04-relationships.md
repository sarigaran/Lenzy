# 4. Database Relationships

Frappe stores each DocType as table `tab<DocType>`; Link fields are varchar FKs to `name` (no DB-level FK constraints — integrity enforced by Frappe link validation + controllers). Child tables carry `parent`, `parenttype`, `parentfield`.

## 4.1 ER diagram

```mermaid
erDiagram
    USER ||--|| CUSTOMER_PROFILE : "1:1"
    CUSTOMER_PROFILE ||--o{ CUSTOMER_ADDRESS : has
    CUSTOMER_PROFILE ||--o{ PRESCRIPTION : owns
    CUSTOMER_PROFILE ||--o| SHOPPING_CART : "active cart"
    CUSTOMER_PROFILE ||--o{ SALES_ORDER : places
    CUSTOMER_PROFILE ||--o{ WISHLIST_ITEM : saves
    CUSTOMER_PROFILE ||--o{ REVIEW : writes

    BRAND ||--o{ PRODUCT : makes
    PRODUCT_CATEGORY ||--o{ PRODUCT : groups
    PRODUCT_CATEGORY ||--o{ PRODUCT_CATEGORY : parent
    PRODUCT ||--|| LENS_SPECIFICATION : "1:1"
    PRODUCT ||--o{ PRODUCT_VARIANT : "SKUs"
    LENS_POWER ||--o{ PRODUCT_VARIANT : "sph/cyl/add"
    PRODUCT ||--o{ REVIEW : receives

    SUPPLIER ||--o{ SUPPLIER_PRODUCT : offers
    PRODUCT_VARIANT ||--o{ SUPPLIER_PRODUCT : "offered by"

    WAREHOUSE ||--o{ INVENTORY : holds
    PRODUCT_VARIANT ||--o{ INVENTORY : "stock per wh"
    PRODUCT_VARIANT ||--o{ STOCK_BATCH : lots
    SUPPLIER ||--o{ STOCK_BATCH : sourced
    STOCK_BATCH ||--o{ STOCK_MOVEMENT : ledger

    SHOPPING_CART ||--o{ CART_ITEM : contains
    CART_ITEM }o--|| PRODUCT_VARIANT : sku

    SALES_ORDER ||--o{ SALES_ORDER_ITEM : contains
    SALES_ORDER ||--o{ ORDER_STATUS_HISTORY : log
    SALES_ORDER }o--o| PRESCRIPTION : "verified by"
    SALES_ORDER }o--o| COUPON : uses
    SALES_ORDER ||--o{ FULFILMENT : "split into"
    SALES_ORDER ||--o{ PAYMENT_RECORD : paid
    SALES_ORDER ||--o{ RETURN_REQUEST : returns
    PRESCRIPTION ||--o{ PRESCRIPTION_VERIFICATION : reviewed

    FULFILMENT ||--o{ FULFILMENT_ITEM : lines
    FULFILMENT }o--o| SUPPLIER : "sourced from"
    FULFILMENT ||--o| PURCHASE_ORDER : "PO"
    FULFILMENT ||--o{ SHIPMENT : legs
    SUPPLIER ||--o{ PURCHASE_ORDER : receives
    PURCHASE_ORDER ||--o{ PURCHASE_ORDER_ITEM : lines
    SHIPMENT ||--o{ SHIPMENT_TRACKING_EVENT : events

    RETURN_REQUEST ||--o{ RETURN_REQUEST_ITEM : lines
    RETURN_REQUEST ||--o{ REFUND_RECORD : refunds
    PAYMENT_RECORD ||--o{ REFUND_RECORD : "refunded against"
```

## 4.2 Cardinalities & rules

| Relationship | Card. | Rule |
|---|---|---|
| User → Customer Profile | 1:1 | unique `user`; created atomically at registration |
| Customer → Address | 1:N | soft delete only once referenced by an order |
| Customer → Shopping Cart | 1:0..1 active | unique active cart; converted carts kept for analytics |
| Product → Lens Specification | 1:1 | required before publishing a contact lens |
| Product → Product Variant | 1:N | variant params ⊂ spec options; unique param combo |
| Supplier ↔ Product Variant | M:N via Supplier Product | supplier-specific cost, availability, priority, lead time |
| Product Variant × Warehouse → Inventory | 1 row per pair | aggregate cache |
| Product Variant → Stock Batch | 1:N | batch = lot + expiry; FEFO allocation source |
| Stock Batch → Stock Movement | 1:N | every qty change = one movement row; same transaction |
| Sales Order → Sales Order Item | 1:N | L/R eyes = two items sharing `line_group` |
| Sales Order → Fulfilment | 1:N | each item qty fully covered by fulfilment items (Σ = item qty) |
| Fulfilment → Purchase Order | 1:0..1 | none for From Stock |
| Fulfilment → Shipment | 1:N | Via Warehouse = inbound leg + outbound leg |
| Sales Order → Payment Record | 1:N | retries/partial payments; Σ captured = paid amount |
| Payment Record → Refund Record | 1:N | Σ refunds ≤ captured |
| Sales Order → Return Request | 1:N | Σ returned qty per item ≤ delivered qty |
| Prescription → Sales Order | 1:N | an approved Rx can cover multiple orders until expiry |
| Any doc → Audit Log | 1:N | Dynamic Link (reference_doctype, reference_name) |

## 4.3 Integrity & concurrency

- **Stock**: `allocation.reserve(so_item, qty)` → `SELECT name FROM tabStock Batch WHERE product_variant=%s AND warehouse=%s AND status='Active' AND expiry_date >= CURDATE() + INTERVAL min_shelf_life DAY AND available_qty > 0 ORDER BY expiry_date, creation FOR UPDATE` → decrement available, increment reserved, insert Stock Movement, update Inventory — one transaction.
- **Status**: `order_state_machine.transition()` loads SO with `for_update=True` to serialise concurrent transitions (e.g. courier webhook vs admin).
- **Idempotency**: unique columns `Sales Order.idempotency_key`, `Payment Record.idempotency_key`, `Payment Record.gateway_payment_id`, `Shipment.idempotency_key`.
- **Deletion**: Frappe link check prevents deleting referenced masters; transactional docs are cancel-only (submittable) or soft-state.

## 4.4 Indexes (beyond Frappe defaults on name/modified)

| Table | Index |
|---|---|
| Product | (is_published, category), (is_published, brand), slug U |
| Product Variant | U(product, sph, cyl, axis, add_power, base_curve, diameter, color), (product, is_active) |
| Supplier Product | U(supplier, product, product_variant), (product_variant, is_active, availability_status) |
| Stock Batch | (product_variant, warehouse, status, expiry_date), U(batch_no, product_variant, supplier) |
| Stock Movement | (stock_batch, posting_datetime), (reference_doctype, reference_name) |
| Inventory | U(product_variant, warehouse) |
| Sales Order | (customer, order_date), (status), idempotency_key U |
| Order Status History | (sales_order, changed_on) |
| Prescription | (customer, status), (expiry_date) |
| Fulfilment | (sales_order), (supplier, status) |
| Purchase Order | (supplier, status) |
| Shipment | (tracking_number), (sales_order) |
| Audit Log | (reference_doctype, reference_name), (user, timestamp), (timestamp) |

## 4.5 Data retention

| Data | Retention | Basis |
|---|---|---|
| Invoices / Sales Orders / Payments | 72 months min | GST Act s.36 |
| Audit Log, access logs | ≥ 180 days (rolling, archive to S3) | CERT-In Directions 2022 |
| Prescriptions + files | while account active + defined period, then erase | DPDP purpose limitation (confirm with counsel) |
| Abandoned carts | 90 days | minimisation |
| Erased customers | profile anonymised; financial records kept with pseudonymised link | DPDP erasure vs legal obligation |
