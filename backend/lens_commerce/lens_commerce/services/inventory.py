"""Inventory operations on top of the stock ledger (services/allocation.py).

- receive_purchase_order: goods from a supplier into a business warehouse (Back-to-Back lines are
  reserved straight to their order line)
- adjust: stock count gain/loss and damage write-off
- expire_batches (daily): expired stock written off, reservations moved off expired or short-dated
  batches where better stock exists
- rebuild_inventory / check_ledger: recompute the Inventory cache and verify batch buckets against
  the Stock Movement ledger

Invariant per batch: received_qty == available + reserved + sold + expired + damaged + returned
(returned = customer returns in quarantine), each bucket equals the ledger sum of moves into it minus
moves out of it, and the net inflow from External equals received_qty.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from lens_commerce.exceptions import InvalidTransitionError, LensCommerceError
from lens_commerce.services import allocation, audit

BUCKETS = {
	"Available": "available_qty",
	"Reserved": "reserved_qty",
	"Sold": "sold_qty",
	"Expired": "expired_qty",
	"Damaged": "damaged_qty",
	"Returned": "returned_qty",
}
RECEIVABLE = ("Confirmed", "Partially Confirmed", "Dispatched", "Partially Received")
ADJUSTMENTS = ("Count Gain", "Count Loss", "Damage")


class StockError(LensCommerceError):
	pass


def _min_expiry():
	return add_days(today(), cint(frappe.get_cached_doc("Lens Commerce Settings").min_shelf_life_days))


# ---------------------------------------------------------------- receiving


def receive_purchase_order(po: str, lines: list[dict], warehouse: str | None = None) -> dict:
	"""Receive PO lines: [{item, qty, damaged_qty?, batch_no?, manufacturing_date?, expiry_date?}].

	Batch details default to what the supplier entered at dispatch. Short-dated goods are refused
	(send them back to the supplier); damaged units are booked straight to Damaged.
	"""
	doc = frappe.get_doc("Purchase Order", po, for_update=True)
	if doc.docstatus != 1 or doc.po_type == "Drop Ship":
		frappe.throw(_("Only warehouse purchase orders can be received"), InvalidTransitionError)
	statuses = RECEIVABLE + (("Sent",) if doc.po_type == "Stock Replenishment" else ())
	if doc.status not in statuses:
		frappe.throw(
			_("Cannot receive a purchase order that is {0}").format(_(doc.status)), InvalidTransitionError
		)
	if not lines:
		frappe.throw(_("Add at least one line to receive"))
	warehouse = warehouse or doc.ship_to_warehouse
	if frappe.db.get_value("Warehouse", warehouse, "warehouse_type") != "Business":
		frappe.throw(_("Receive into a business warehouse"))

	rows = {r.name: r for r in doc.items}
	min_expiry = _min_expiry()
	batches = []
	for ln in lines:
		row = rows.get(str(ln.get("item")))
		if not row:
			frappe.throw(_("Unknown purchase order line {0}").format(ln.get("item")))
		good, damaged = cint(ln.get("qty")), cint(ln.get("damaged_qty"))
		expected = cint(row.dispatched_qty) or cint(row.confirmed_qty) or cint(row.qty)
		open_qty = expected - cint(row.received_qty)
		if good < 0 or damaged < 0 or not 0 < good + damaged <= open_qty:
			frappe.throw(_("Row {0}: received quantity must be between 1 and {1}").format(row.idx, open_qty))
		batch_no = (ln.get("batch_no") or row.batch_no or "").strip()
		mfg = ln.get("manufacturing_date") or row.manufacturing_date
		exp = ln.get("expiry_date") or row.expiry_date
		if not (batch_no and mfg and exp):
			frappe.throw(
				_("Row {0}: batch number, manufacturing and expiry dates are required").format(row.idx)
			)
		if good and getdate(exp) < getdate(min_expiry):
			frappe.throw(
				_("Row {0}: batch {1} expires on {2}; do not accept stock expiring before {3}").format(
					row.idx, batch_no, exp, min_expiry
				),
				StockError,
			)
		batch = allocation.receive(
			row.product_variant,
			good + damaged,
			doc.supplier,
			warehouse,
			batch_no,
			mfg,
			exp,
			unit_cost=flt(row.unit_cost),
			reference_doctype="Purchase Order",
			reference_name=doc.name,
			remarks=f"PO line {row.idx}",
		)
		if damaged:
			allocation.move(
				batch,
				damaged,
				"Available",
				"Damaged",
				"Damage Write-off",
				"Purchase Order",
				doc.name,
				None,
				"Damaged on receipt",
			)
		if good and doc.po_type == "Back-to-Back" and row.sales_order_item and doc.sales_order:
			_reserve_for_order(doc.sales_order, row.sales_order_item, batch, good)
		row.received_qty = cint(row.received_qty) + good + damaged
		batches.append(batch)

	fully = all(
		cint(r.received_qty) >= (cint(r.dispatched_qty) or cint(r.confirmed_qty) or cint(r.qty))
		for r in doc.items
	)
	doc.status = "Received" if fully else "Partially Received"
	doc.flags.ignore_permissions = True
	doc.flags.via_purchasing = True
	doc.save()
	if fully:
		if doc.fulfilment:
			frappe.db.set_value("Fulfilment", doc.fulfilment, "status", "Received at Warehouse")
		for ship in frappe.get_all(
			"Shipment",
			filters={
				"purchase_order": doc.name,
				"leg": "Supplier to Warehouse",
				"status": ("not in", ("Delivered", "Lost")),
			},
			pluck="name",
		):
			frappe.db.set_value("Shipment", ship, {"status": "Delivered", "delivered_on": today()})
	audit.log(
		"Update", "Purchase Order", doc.name, remarks=f"Received into {warehouse}: {', '.join(batches)}"
	)
	return {"status": doc.status, "batches": batches}


def _reserve_for_order(order: str, item: str, batch: str, qty: int):
	"""Back-to-Back goods belong to their order line: reserve them, up to what the line still needs."""
	so = frappe.db.get_value("Sales Order", order, ["status", "docstatus"], as_dict=True)
	if so.docstatus != 1 or so.status == "Cancelled":
		return  # order gone: goods stay available stock
	line_qty = cint(frappe.db.get_value("Sales Order Item", item, "qty"))
	held = sum(cint(r.qty) for r in allocation.reserved_rows("Sales Order", order) if r.reference_row == item)
	take = min(qty, line_qty - held)
	if take > 0:
		allocation.reserve_from_batch(batch, take, "Sales Order", order, item)
	if held + max(take, 0) >= line_qty:
		frappe.db.set_value("Sales Order Item", item, "item_status", "Reserved")


# ---------------------------------------------------------------- adjustments


def adjust(stock_batch: str, adjustment: str, qty: int, reason: str) -> dict:
	"""Stock count correction or damage write-off on one batch (always with a reason)."""
	qty = cint(qty)
	reason = (reason or "").strip()
	if adjustment not in ADJUSTMENTS:
		frappe.throw(_("Unknown adjustment {0}").format(adjustment))
	if qty <= 0:
		frappe.throw(_("Quantity must be greater than 0"))
	if len(reason) < 3:
		frappe.throw(_("Give a reason for the adjustment"))
	batch = frappe.get_doc("Stock Batch", stock_batch, for_update=True)
	if adjustment == "Count Gain":
		# received_qty is set-once for users; adjustments change it through the ledger only
		batch.db_set("received_qty", cint(batch.received_qty) + qty, update_modified=False)
		allocation.move(batch.name, qty, "External", "Available", "Adjustment", remarks=reason)
	elif adjustment == "Count Loss":
		allocation.move(batch.name, qty, "Available", "External", "Adjustment", remarks=reason)
		batch.db_set("received_qty", cint(batch.received_qty) - qty, update_modified=False)
	else:
		allocation.move(batch.name, qty, "Available", "Damaged", "Damage Write-off", remarks=reason)
	audit.log(
		"Update", "Stock Batch", stock_batch, changes=[{"field": adjustment, "to": qty}], remarks=reason
	)
	return _batch_view(stock_batch)


def _batch_view(name: str) -> dict:
	return frappe.db.get_value(
		"Stock Batch",
		name,
		["name", "status", "received_qty", *BUCKETS.values()],
		as_dict=True,
	)


# ---------------------------------------------------------------- expiry


def expire_batches() -> dict:
	"""Daily. Expired batches: reservations moved to valid stock (or flagged), available written off.
	Short-dated batches: reservations moved to longer-dated stock when there is some. Statuses refreshed."""
	stats = {"written_off": 0, "moved": 0, "unresolved": 0}
	min_expiry = _min_expiry()
	for b in frappe.get_all(
		"Stock Batch",
		filters={"expiry_date": ("<", min_expiry), "reserved_qty": (">", 0)},
		fields=["name", "expiry_date"],
		order_by="expiry_date, name",
	):
		expired = getdate(b.expiry_date) < getdate(today())
		for r in _batch_reservations(b.name):
			moved, unresolved = _swap_reservation(b.name, r, force=expired)
			stats["moved"] += moved
			stats["unresolved"] += unresolved
	for name in frappe.get_all(
		"Stock Batch", filters={"expiry_date": ("<", today()), "available_qty": (">", 0)}, pluck="name"
	):
		qty = cint(frappe.db.get_value("Stock Batch", name, "available_qty"))
		allocation.move(name, qty, "Available", "Expired", "Expiry Write-off", remarks="Expired")
		stats["written_off"] += qty
	refresh_statuses()
	return stats


def _batch_reservations(batch: str) -> list[dict]:
	return frappe.db.sql(
		"""
		select reference_doctype, reference_name, reference_row,
			sum(case movement_type when 'Reservation' then qty else -qty end) as qty
		from `tabStock Movement`
		where stock_batch = %s and movement_type in ('Reservation', 'Reservation Release', 'Sale')
		group by reference_doctype, reference_name, reference_row
		having qty > 0
		""",
		batch,
		as_dict=True,
	)


def _swap_reservation(batch: str, r, force: bool) -> tuple[int, int]:
	"""Move one order line's reservation off a bad batch. Returns (qty moved, qty left unresolved)."""
	if r.reference_doctype != "Sales Order":
		return 0, 0
	variant = frappe.db.get_value("Sales Order Item", r.reference_row, "product_variant")
	available = sum(cint(b.available_qty) for b in allocation.lock_allocatable_batches(variant))
	qty = cint(r.qty)
	take = min(qty, available)
	if not take and not force:
		return 0, 0  # short-dated but still in date: keep it until better stock arrives
	moved = 0
	if take:
		allocation.move(
			batch,
			take,
			"Reserved",
			"Available",
			"Reservation Release",
			"Sales Order",
			r.reference_name,
			r.reference_row,
			"Batch short-dated or expired",
		)
		allocation.reserve(variant, take, "Sales Order", r.reference_name, r.reference_row)
		moved = take
	left = qty - take
	if left and force:
		allocation.move(
			batch,
			left,
			"Reserved",
			"Available",
			"Reservation Release",
			"Sales Order",
			r.reference_name,
			r.reference_row,
			"Batch expired",
		)
		frappe.db.set_value("Sales Order Item", r.reference_row, "item_status", "Pending")
		frappe.get_doc(
			{
				"doctype": "Comment",
				"comment_type": "Info",
				"reference_doctype": "Sales Order",
				"reference_name": r.reference_name,
				"content": _(
					"{0} reserved unit(s) expired and no other stock is available. Source from a supplier."
				).format(left),
			}
		).insert(ignore_permissions=True)
		return moved, left
	return moved, 0


def refresh_statuses():
	"""Recompute stored batch statuses (Active / Near Expiry / Expired / Depleted)."""
	for name in frappe.get_all("Stock Batch", filters={"status": ("not in", ("Quarantined",))}, pluck="name"):
		doc = frappe.get_doc("Stock Batch", name)
		status = doc.compute_status()
		if status != doc.status:
			doc.db_set("status", status, update_modified=False)


# ---------------------------------------------------------------- cache & ledger checks


def rebuild_inventory(product_variant: str | None = None) -> int:
	"""Recompute Inventory rows from Stock Batches. Returns the number of rows changed."""
	filters = {"product_variant": product_variant} if product_variant else {}
	totals: dict[tuple[str, str], dict] = {}
	for b in frappe.get_all(
		"Stock Batch",
		filters=filters,
		fields=["product_variant", "warehouse", "available_qty", "reserved_qty", "sold_qty"],
	):
		t = totals.setdefault(
			(b.product_variant, b.warehouse), {"available_qty": 0, "reserved_qty": 0, "sold_qty": 0}
		)
		for f in t:
			t[f] += cint(b.get(f))
	changed = 0
	for inv in frappe.get_all(
		"Inventory",
		filters=filters,
		fields=["name", "product_variant", "warehouse", "available_qty", "reserved_qty", "sold_qty"],
	):
		want = totals.pop(
			(inv.product_variant, inv.warehouse), {"available_qty": 0, "reserved_qty": 0, "sold_qty": 0}
		)
		if any(cint(inv.get(f)) != v for f, v in want.items()):
			frappe.db.set_value("Inventory", inv.name, want, update_modified=False)
			changed += 1
	for (variant, warehouse), want in totals.items():
		doc = frappe.get_doc(
			{"doctype": "Inventory", "product_variant": variant, "warehouse": warehouse, **want}
		)
		doc.flags.from_stock_ledger = True
		doc.insert(ignore_permissions=True)
		changed += 1
	return changed


def check_ledger(stock_batch: str | None = None) -> list[dict]:
	"""Batches whose buckets disagree with the ledger or break the received-qty invariant."""
	cond, args = ("where m.stock_batch = %(b)s", {"b": stock_batch}) if stock_batch else ("", {})
	ledger: dict[str, dict[str, int]] = {}
	for batch, from_b, to_b, qty in frappe.db.sql(
		f"""select m.stock_batch, m.from_bucket, m.to_bucket, sum(m.qty)
		from `tabStock Movement` m {cond} group by m.stock_batch, m.from_bucket, m.to_bucket""",
		args,
	):
		d = ledger.setdefault(batch, {})
		d[from_b] = d.get(from_b, 0) - cint(qty)
		d[to_b] = d.get(to_b, 0) + cint(qty)
	problems = []
	for b in frappe.get_all(
		"Stock Batch",
		filters={"name": stock_batch} if stock_batch else {},
		fields=["name", "received_qty", *BUCKETS.values()],
	):
		d = ledger.get(b.name, {})
		issues = [
			f"{bucket}: batch {cint(b.get(field))} vs ledger {d.get(bucket, 0)}"
			for bucket, field in BUCKETS.items()
			if cint(b.get(field)) != d.get(bucket, 0)
		]
		total = sum(cint(b.get(f)) for f in BUCKETS.values())
		if total != cint(b.received_qty):
			issues.append(f"received {cint(b.received_qty)} vs buckets {total}")
		if -d.get("External", 0) != cint(b.received_qty):
			issues.append(f"net external inflow {-d.get('External', 0)} vs received {cint(b.received_qty)}")
		if issues:
			problems.append({"batch": b.name, "issues": issues})
	return problems


def ledger_check_job():
	"""Weekly job: repair the Inventory cache and report ledger mismatches to the error log."""
	changed = rebuild_inventory()
	problems = check_ledger()
	if changed or problems:
		frappe.log_error(
			title="Lens Commerce: stock ledger check",
			message=frappe.as_json({"inventory_rows_fixed": changed, "ledger_problems": problems[:100]}),
		)
