# 6. Workflows

## 6.1 Customer

```
Browse/Filter ─▶ Product page ─▶ Lens configurator
                                   ├─ Right eye: SPH [CYL AXIS] [ADD] BC DIA [colour] qty
                                   ├─ Left eye:  same (or "same as right")
                                   └─ resolve_variant → price, stock, ETA
      ─▶ Add to cart (guest: local store │ logged-in: server cart)
      ─▶ Login/Register (guest cart merged)
      ─▶ Checkout: address → pincode check → Rx step (select approved Rx / upload new / "send later")
                   → payment method (COD now; gateway later) → summary (GST split) → Place order
      ─▶ Confirmation page + email/SMS
      ─▶ Account: track order (status timeline + shipments), cancel before dispatch,
                  download invoice, request return within window, review after delivery
```

Rx step behaviour depends on `rx_required_mode`. If Rx needed and none approved → order created in `Prescription Pending`; stock reserved; customer can upload from order page.

## 6.2 Optometrist (Prescription reviewer, Desk)

```
Queue: Prescription Verification (Pending)  ─▶ Start review (Under Review)
  ├─ check file legibility, validity date, prescriber details
  ├─ compare Rx values with order lines (service highlights mismatches: SPH/CYL/AXIS/ADD/BC/DIA)
  ├─ Approve  ─▶ Prescription Approved ─▶ order auto → Processing (if payment OK)
  ├─ Needs Info ─▶ customer notified; order back to Prescription Pending
  └─ Reject (reason) ─▶ customer notified; order Prescription Pending (or Cancelled after N days)
```
Spectacle Rx: reviewer must not auto-convert; requires Needs Info (vertex conversion is a clinical decision above ±4.00).

## 6.3 Admin / Operations (Desk)

```
New order (Processing)
  ─▶ Route order (fulfilment_router):
       for each line:
         1. own Business warehouse has FEFO-valid stock → Fulfilment(From Stock)
         2. else pick supplier from Supplier Product:
              active, licence valid, available, sorted by (covers most lines in order,
              priority, cost, lead time)
              method = Direct Supplier Ship if supplier.supports_direct_shipping
                       AND settings.allow_direct_supplier_shipping
                       else Via Warehouse
       group lines by (source, method) → N Fulfilments          → status Supplier Assigned
  ─▶ (optional manual override per fulfilment)
  ─▶ Create POs (Drop Ship / Back-to-Back), send to supplier   → Purchase Order Created
  ─▶ All POs confirmed (+ own-stock fulfilments packed)        → Confirmed
  ─▶ Shipments:
       From Stock:   pack → Shipment(Warehouse→Customer)       → Dispatched → Shipped
       Direct:       supplier adds dispatch → Shipment(Supplier→Customer)
       Via WH:       supplier dispatch → Shipment(Supplier→WH) → receive at WH (batch+expiry,
                     Stock Batch + Receipt + Reservation) → pack → Shipment(WH→Customer)
  ─▶ Delivered (courier update / manual POD) → stock Reserved→Sold, COD Payment captured
  ─▶ Returns: approve → pickup → receive (Quarantine) → inspect → Refund Record → Refunded
```

Other admin flows: catalogue management (product → spec → generate variants → publish), supplier onboarding (licence check), stock receiving & adjustments, near-expiry handling, review moderation, coupon management, reports.

## 6.4 Supplier (Desk with Supplier User role, or portal later)

```
Notification (email) of new PO ─▶ open PO (only own POs visible)
  ├─ Confirm (per-line qty, supplier ref, expected dispatch)  ─▶ PO Confirmed
  ├─ Partially confirm ─▶ router re-routes remaining qty
  └─ Reject (reason) ─▶ router reassigns to next supplier
Dispatch ─▶ enter carrier, AWB, batch no, mfg/expiry per line
         ─▶ system rejects batches expiring before min_shelf_life_days
Maintain availability/cost in Supplier Product (bulk update)
```
Drop-ship POs show customer name/phone/address only (no Rx, no email, no order value) — data minimisation.

## 6.5 Order state machine

`services/order_state_machine.py` holds the transition map, guards and side effects. All changes go through `transition(order, to_status, source, reason)`, which locks the order row, validates, writes Order Status History + Audit Log, runs side effects, enqueues notifications after commit.

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> PrescriptionPending: Rx required, none approved
    Pending --> Processing: Rx not required or already approved; payment OK
    PrescriptionPending --> PrescriptionUnderReview: Rx submitted
    PrescriptionUnderReview --> PrescriptionApproved
    PrescriptionUnderReview --> PrescriptionPending: rejected / needs info
    PrescriptionApproved --> Processing
    Processing --> SupplierAssigned: routed
    SupplierAssigned --> PurchaseOrderCreated
    SupplierAssigned --> Confirmed: all From Stock
    PurchaseOrderCreated --> Confirmed: all POs confirmed
    PurchaseOrderCreated --> SupplierAssigned: PO rejected, re-route
    Confirmed --> Dispatched
    Dispatched --> Shipped
    Shipped --> Delivered
    Delivered --> ReturnRequested
    ReturnRequested --> Delivered: return rejected
    ReturnRequested --> Returned
    Returned --> Refunded
    Pending --> Cancelled
    PrescriptionPending --> Cancelled
    PrescriptionUnderReview --> Cancelled
    PrescriptionApproved --> Cancelled
    Processing --> Cancelled
    SupplierAssigned --> Cancelled
    PurchaseOrderCreated --> Cancelled
    Confirmed --> Cancelled
    Cancelled --> Refunded: prepaid amount refunded
```

### Guards & side effects

| To status | Guard | Side effects |
|---|---|---|
| Prescription Pending | order needs Rx and no approved valid Rx linked | notify customer to upload |
| Prescription Under Review | linked Rx Submitted; verification exists | notify optometrist queue |
| Prescription Approved | Rx Approved, not expired, values match every lens line | – |
| Processing | Rx satisfied (or not required) AND (COD OR payment Captured) | enqueue routing |
| Supplier Assigned | every item fully covered by fulfilments | – |
| Purchase Order Created | every supplier fulfilment has submitted PO | email POs to suppliers |
| Confirmed | all POs Confirmed; own-stock reservations held | notify customer (ETA) |
| Dispatched | ≥1 shipment dispatched for every fulfilment (Via WH: outbound leg) | – |
| Shipped | all customer-bound shipments In Transit | notify with tracking |
| Delivered | all customer-bound shipments Delivered | Reserved→Sold; COD captured; set delivered_on; request review (D+3) |
| Cancelled | current status before Dispatched; staff or customer (customer only before Supplier Assigned... configurable) | release reservations; cancel open POs + notify suppliers; cancel pending payments; if paid → create Refund Record (Pending) |
| Return Requested | Return Request created within window | – |
| Returned | Return Request Received + Inspected | stock → Quarantine; item returned_qty |
| Refunded | Σ processed refunds = refundable amount | payment_status Refunded |

Invalid transitions raise `InvalidTransitionError` (HTTP 409). Admin "force" requires Lens Admin + reason, still logged.

Fulfilment and PO have their own smaller state machines; order status is recomputed (`recompute_order_status`) whenever a fulfilment/PO/shipment changes, using the least-advanced fulfilment.

### Frappe Workflow usage
| DocType | States | Roles |
|---|---|---|
| Prescription Verification | Pending → Under Review → Approved / Rejected / Needs Info | Optometrist |
| Return Request | Requested → Approved/Rejected → Pickup Scheduled → Received → Inspected → Refund Initiated → Closed | Order Manager, Finance |
| Review | Pending → Approved / Rejected | Catalog Manager |
