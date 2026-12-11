"""Customer returns, quarantine stock and refunds (docs/06-workflows.md §6.3).

Return Request: Requested -> Approved / Rejected -> Pickup Scheduled -> Received -> Inspected
-> Refund Initiated -> Closed.

Stock: received units go Sold -> Returned on the batch they were sold from (Returned is the
quarantine bucket; quarantined units are never allocated). Inspection restocks accepted, sealed,
in-date units (Returned -> Available) and writes off other accepted units (Returned -> Damaged);
units not accepted stay in Returned for staff to send back. Units a supplier shipped directly are
booked into the returns warehouse under the supplier's lot.

Refunds: one Refund Record per payout, never more than was paid (Refund Record.validate) nor more than
the accepted items are worth; Finance marks it Processed (with the bank reference) or Failed.

All functions act with ignore_permissions; callers (api.v1.returns / admin) check access.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_datetime, getdate, now_datetime, today

from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import allocation, audit
from lens_commerce.services import order_state_machine as osm

OPEN = ("Requested", "Approved", "Pickup Scheduled", "Received", "Inspected", "Refund Initiated")
REASONS = (
	"Wrong Product",
	"Wrong Power Delivered",
	"Damaged in Transit",
	"Near or Past Expiry",
	"Defective",
	"Other",
)
CONDITIONS = ("Sealed", "Opened", "Damaged")
REFUND_METHODS = ("Original Method", "Bank Transfer", "Store Credit")
RETURNABLE_ORDER = ("Delivered", "Return Requested")


# ---------------------------------------------------------------- eligibility


def window_days() -> int:
	return cint(frappe.db.get_single_value("Lens Commerce Settings", "return_window_days")) or 7


def window_until(so) -> str | None:
	"""Last day a return can be requested (delivery date + window)."""
	if not so.delivered_on:
		return None
	return str(getdate(add_days(get_datetime(so.delivered_on), window_days())))


def returnable_qty(order: str, exclude: str | None = None) -> dict[str, int]:
	"""Per Sales Order Item: units the customer may still ask to return."""
	pending = dict(
		frappe.db.sql(
			"""
			select ri.sales_order_item, sum(ri.qty) from `tabReturn Request Item` ri
			join `tabReturn Request` r on r.name = ri.parent and ri.parenttype = 'Return Request'
			where r.sales_order = %s and r.name != %s and r.status not in ('Rejected', 'Closed')
			group by ri.sales_order_item
			""",
			(order, exclude or ""),
		)
	)
	return {
		r.name: max(cint(r.qty) - cint(r.returned_qty) - cint(pending.get(r.name)), 0)
		for r in frappe.get_all(
			"Sales Order Item",
			filters={"parent": order, "parenttype": "Sales Order", "item_status": ("!=", "Cancelled")},
			fields=["name", "qty", "returned_qty"],
		)
	}


def can_return(so) -> bool:
	until = window_until(so)
	return bool(
		so.docstatus == 1
		and so.status in RETURNABLE_ORDER
		and until
		and getdate(until) >= getdate(today())
		and any(returnable_qty(so.name).values())
	)


# ---------------------------------------------------------------- customer request


def create(
	customer: str,
	order: str,
	items: list[dict],
	reason_category: str,
	description: str | None = None,
	resolution: str = "Refund",
) -> str:
	"""Customer asks to return items: [{item: Sales Order Item, qty, condition?}]."""
	so = frappe.db.get_value(
		"Sales Order", order, ["name", "customer", "status", "docstatus"], as_dict=True, for_update=True
	)
	if not so or so.customer != customer:
		frappe.throw(_("Order not found"), frappe.DoesNotExistError)
	if reason_category not in REASONS:
		frappe.throw(_("Choose a reason for the return"))
	if resolution not in ("Refund", "Replacement"):
		frappe.throw(_("Unknown resolution {0}").format(resolution))
	description = (description or "").strip()[:1000]
	if reason_category == "Other" and len(description) < 5:
		frappe.throw(_("Tell us briefly what is wrong"))
	rows, seen = [], set()
	for ln in items or []:
		item = str(ln.get("item") or "")
		if item in seen:
			frappe.throw(_("Each item can appear once"))
		seen.add(item)
		condition = ln.get("condition") or "Sealed"
		if condition not in CONDITIONS:
			frappe.throw(_("Unknown condition {0}").format(condition))
		rows.append({"sales_order_item": item, "qty": cint(ln.get("qty")), "condition": condition})
	if not rows:
		frappe.throw(_("Choose at least one item to return"))
	doc = frappe.get_doc(
		{
			"doctype": "Return Request",
			"sales_order": order,
			"reason_category": reason_category,
			"resolution": resolution,
			"description": description or None,
			"items": rows,
		}
	)
	doc.insert(ignore_permissions=True)  # controller checks the window and the returnable quantities
	if so.status == "Delivered":
		osm.transition(order, "Return Requested", source="Customer", reason=f"Return {doc.name} requested")
	audit.log("Create", "Return Request", doc.name, remarks=reason_category)
	return doc.name


# ---------------------------------------------------------------- staff steps


def _get(name: str, statuses: tuple[str, ...], action: str):
	doc = frappe.get_doc("Return Request", name, for_update=True)
	if doc.status not in statuses:
		frappe.throw(
			_("Cannot {0} a return that is {1}").format(action, _(doc.status)), InvalidTransitionError
		)
	return doc


def _set_status(doc, status: str, remarks: str | None = None):
	before = doc.status
	doc.status = status
	doc.flags.ignore_permissions = True
	doc.flags.via_returns = True
	doc.save()
	audit.log(
		"Status Change",
		"Return Request",
		doc.name,
		changes=[{"field": "status", "from": before, "to": status}],
		remarks=remarks,
	)


def approve(name: str) -> dict:
	doc = _get(name, ("Requested",), "approve")
	_set_status(doc, "Approved")
	return {"status": doc.status}


def reject(name: str, reason: str) -> dict:
	reason = (reason or "").strip()
	if len(reason) < 5:
		frappe.throw(_("Give the customer a reason for rejecting the return"))
	doc = _get(name, ("Requested", "Approved", "Pickup Scheduled"), "reject")
	doc.rejection_reason = reason[:500]
	_set_status(doc, "Rejected", reason)
	_settle_order(doc.sales_order, reason)
	return {"status": doc.status}


def _settle_order(order: str, reason: str):
	"""No open return left on an order still in Return Requested: back to Delivered."""
	if frappe.db.get_value("Sales Order", order, "status") != "Return Requested":
		return
	if frappe.db.exists("Return Request", {"sales_order": order, "status": ("in", OPEN)}):
		return
	osm.transition(order, "Delivered", source="Admin", reason=f"Return closed: {reason}"[:500])


def schedule_pickup(name: str, carrier: str, tracking_number: str, tracking_url: str | None = None) -> dict:
	"""Courier collects the parcel from the customer: a Customer to Warehouse shipment."""
	doc = _get(name, ("Approved",), "schedule a pickup for")
	carrier, tracking_number = (carrier or "").strip(), (tracking_number or "").strip()
	if not carrier or not tracking_number:
		frappe.throw(_("Carrier and tracking number are required"))
	fulfilment = frappe.db.get_value("Sales Order Item", doc.items[0].sales_order_item, "fulfilment")
	if not fulfilment:
		frappe.throw(_("The returned item has no fulfilment to attach the pickup to"))
	shipment = frappe.get_doc(
		{
			"doctype": "Shipment",
			"fulfilment": fulfilment,
			"sales_order": doc.sales_order,
			"leg": "Customer to Warehouse",
			"status": "Created",
			"carrier": carrier[:140],
			"tracking_number": tracking_number[:140],
			"tracking_url": (tracking_url or "").strip()[:500] or None,
			"tracking_events": [
				{"event_time": now_datetime(), "status": "Pickup Scheduled", "source": "Manual"}
			],
		}
	).insert(ignore_permissions=True)
	doc.return_shipment = shipment.name
	_set_status(doc, "Pickup Scheduled", f"{carrier} {tracking_number}")
	return {"status": doc.status, "shipment": shipment.name}


def receive(name: str, lines: list[dict]) -> dict:
	"""Parcel arrived: [{row: Return Request Item, qty, condition?}]. Units go into quarantine."""
	doc = _get(name, ("Approved", "Pickup Scheduled"), "receive")
	rows = {r.name: r for r in doc.items}
	got = 0
	for ln in lines or []:
		row = rows.get(str(ln.get("row")))
		if not row:
			frappe.throw(_("Unknown return line {0}").format(ln.get("row")))
		qty = cint(ln.get("qty"))
		if not 0 <= qty <= cint(row.qty):
			frappe.throw(_("Row {0}: received quantity must be between 0 and {1}").format(row.idx, row.qty))
		if ln.get("condition"):
			if ln["condition"] not in CONDITIONS:
				frappe.throw(_("Unknown condition {0}").format(ln["condition"]))
			row.condition = ln["condition"]
		if qty:
			_into_quarantine(doc, row, qty)
		row.received_qty = qty
		got += qty
	if not got:
		frappe.throw(_("Nothing was received; reject the return instead"))
	if doc.return_shipment:
		ship = frappe.get_doc("Shipment", doc.return_shipment, for_update=True)
		if ship.status not in ("Delivered", "Lost"):
			now = now_datetime()
			ship.status, ship.delivered_on = "Delivered", now
			ship.dispatched_on = ship.dispatched_on or now
			ship.append(
				"tracking_events",
				{
					"event_time": now,
					"status": "Delivered",
					"remarks": "Received at warehouse",
					"source": "Manual",
				},
			)
			ship.save(ignore_permissions=True)
	_set_status(doc, "Received", f"{got} unit(s) into quarantine")
	return {"status": doc.status, "received": got}


def _sold_batches(order: str, item: str) -> list[dict]:
	"""Batches a line was sold from, with units not yet taken back."""
	return frappe.db.sql(
		"""
		select stock_batch,
			sum(case when movement_type = 'Sale' then qty
				when movement_type = 'Customer Return' and from_bucket = 'Sold' then -qty else 0 end) as qty
		from `tabStock Movement`
		where reference_doctype = 'Sales Order' and reference_name = %s and reference_row = %s
		group by stock_batch having qty > 0 order by stock_batch
		""",
		(order, item),
		as_dict=True,
	)


def _into_quarantine(doc, row, qty: int):
	remark = f"Return {doc.name}"
	left = qty
	for b in _sold_batches(doc.sales_order, row.sales_order_item):
		take = min(left, cint(b.qty))
		allocation.move(
			b.stock_batch,
			take,
			"Sold",
			"Returned",
			"Customer Return",
			"Sales Order",
			doc.sales_order,
			row.sales_order_item,
			remark,
		)
		left -= take
		if not left:
			return
	# shipped by the supplier directly: book the supplier's lot into the returns warehouse
	po_row = frappe.db.sql(
		"""
		select po.supplier, poi.batch_no, poi.manufacturing_date, poi.expiry_date, poi.unit_cost
		from `tabPurchase Order Item` poi
		join `tabPurchase Order` po on po.name = poi.parent and poi.parenttype = 'Purchase Order'
		where po.sales_order = %s and poi.sales_order_item = %s and po.po_type = 'Drop Ship'
			and po.docstatus = 1 and ifnull(poi.batch_no, '') != ''
		order by po.creation desc limit 1
		""",
		(doc.sales_order, row.sales_order_item),
		as_dict=True,
	)
	if not po_row:
		frappe.throw(_("Row {0}: cannot trace the batch of {1} returned unit(s)").format(row.idx, left))
	p = po_row[0]
	batch_no = p.batch_no.strip().upper()
	batch = frappe.db.get_value(
		"Stock Batch",
		{"batch_no": batch_no, "product_variant": row.product_variant, "supplier": p.supplier},
		"name",
		for_update=True,
	)
	if batch:
		frappe.db.set_value(
			"Stock Batch",
			batch,
			"received_qty",
			cint(frappe.db.get_value("Stock Batch", batch, "received_qty")) + left,
			update_modified=False,
		)
	else:
		batch = (
			frappe.get_doc(
				{
					"doctype": "Stock Batch",
					"batch_no": batch_no,
					"product_variant": row.product_variant,
					"supplier": p.supplier,
					"warehouse": returns_warehouse(),
					"manufacturing_date": p.manufacturing_date,
					"expiry_date": p.expiry_date,
					"received_qty": left,
					"unit_cost": p.unit_cost,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	allocation.move(
		batch,
		left,
		"External",
		"Returned",
		"Customer Return",
		"Sales Order",
		doc.sales_order,
		row.sales_order_item,
		f"{remark} (shipped by supplier)",
	)


def returns_warehouse() -> str:
	wh = frappe.db.get_value(
		"Warehouse", {"warehouse_type": "Quarantine", "is_active": 1}, "name", order_by="creation asc"
	)
	if not wh:
		frappe.throw(_("No active quarantine warehouse for returned goods"))
	return wh


def _held(order: str, item: str) -> list[dict]:
	"""Returned (quarantined) units of a line per batch."""
	return frappe.db.sql(
		"""
		select m.stock_batch,
			sum(case when m.to_bucket = 'Returned' then m.qty when m.from_bucket = 'Returned' then -m.qty else 0 end)
				as qty
		from `tabStock Movement` m
		where m.reference_doctype = 'Sales Order' and m.reference_name = %s and m.reference_row = %s
			and (m.to_bucket = 'Returned' or m.from_bucket = 'Returned')
		group by m.stock_batch having qty > 0 order by m.stock_batch
		""",
		(order, item),
		as_dict=True,
	)


def inspect(name: str, lines: list[dict], notes: str | None = None) -> dict:
	"""Inspection: [{row, accepted_qty, condition?}]. Accepted sealed, in-date units go back to stock;
	sealed units of a supplier lot in the returns warehouse stay quarantined for the supplier; other
	accepted units are written off; units not accepted stay in quarantine."""
	doc = _get(name, ("Received",), "inspect")
	rows = {r.name: r for r in doc.items}
	min_expiry = getdate(
		add_days(today(), cint(frappe.get_cached_doc("Lens Commerce Settings").min_shelf_life_days))
	)
	for ln in lines or []:
		row = rows.get(str(ln.get("row")))
		if not row:
			frappe.throw(_("Unknown return line {0}").format(ln.get("row")))
		accepted = cint(ln.get("accepted_qty"))
		if not 0 <= accepted <= cint(row.received_qty):
			frappe.throw(
				_("Row {0}: accepted quantity must be between 0 and {1}").format(row.idx, row.received_qty)
			)
		if ln.get("condition"):
			if ln["condition"] not in CONDITIONS:
				frappe.throw(_("Unknown condition {0}").format(ln["condition"]))
			row.condition = ln["condition"]
		row.accepted_qty = accepted
	refund = 0.0
	restocked = written_off = held = 0
	for row in doc.items:
		accepted = cint(row.accepted_qty)
		if not accepted:
			continue
		left = accepted
		for b in _held(doc.sales_order, row.sales_order_item):
			take = min(left, cint(b.qty))
			if take <= 0:
				continue
			batch = frappe.db.get_value(
				"Stock Batch", b.stock_batch, ["expiry_date", "warehouse"], as_dict=True
			)
			sellable = frappe.db.get_value("Warehouse", batch.warehouse, "is_sellable")
			if row.condition == "Sealed" and sellable and getdate(batch.expiry_date) >= min_expiry:
				allocation.move(
					b.stock_batch, take, "Returned", "Available", "Customer Return",
					"Sales Order", doc.sales_order, row.sales_order_item, f"Return {doc.name}: restocked",
				)  # fmt: skip
				restocked += take
			elif row.condition == "Sealed" and not sellable:
				held += take  # supplier's lot in the returns warehouse: stays quarantined for the supplier
			else:
				allocation.move(
					b.stock_batch, take, "Returned", "Damaged", "Damage Write-off",
					"Sales Order", doc.sales_order, row.sales_order_item,
					f"Return {doc.name}: {row.condition.lower()}, not resaleable",
				)  # fmt: skip
				written_off += take
			left -= take
			if not left:
				break
		so_item = frappe.db.get_value(
			"Sales Order Item", row.sales_order_item, ["qty", "amount", "returned_qty"], as_dict=True
		)
		returned = cint(so_item.returned_qty) + accepted
		frappe.db.set_value(
			"Sales Order Item",
			row.sales_order_item,
			{
				"returned_qty": returned,
				**({"item_status": "Returned"} if returned >= cint(so_item.qty) else {}),
			},
		)
		refund += flt(so_item.amount) * accepted / max(cint(so_item.qty), 1)
	doc.inspection_notes = (notes or "").strip()[:1000] or doc.inspection_notes
	doc.refund_amount = flt(refund, 2) if doc.resolution == "Refund" else 0
	accepted_total = sum(cint(r.accepted_qty) for r in doc.items)
	if not accepted_total:
		doc.rejection_reason = doc.rejection_reason or "Nothing was accepted at inspection"
		_set_status(doc, "Closed", "nothing accepted")
		_settle_order(doc.sales_order, "nothing accepted at inspection")
		return {"status": doc.status, "refund_amount": 0}
	closes = doc.resolution != "Refund" or not doc.refund_amount
	_set_status(
		doc,
		"Closed" if closes else "Inspected",
		f"restocked {restocked}, written off {written_off}, held {held}",
	)
	if frappe.db.get_value("Sales Order", doc.sales_order, "status") == "Return Requested":
		osm.transition(doc.sales_order, "Returned", source="Admin", reason=f"Return {doc.name} inspected")
	return {
		"status": doc.status,
		"refund_amount": doc.refund_amount,
		"restocked": restocked,
		"written_off": written_off,
		"held": held,
	}


# ---------------------------------------------------------------- refunds


def _refundable_payment(order: str):
	rows = frappe.get_all(
		"Payment Record",
		filters={"sales_order": order, "docstatus": 1, "status": ("in", ("Captured", "Partially Refunded"))},
		fields=["name", "amount", "payment_method"],
		order_by="creation desc",
		limit=1,
	)
	if not rows:
		frappe.throw(_("Order {0} has no captured payment to refund").format(order))
	return rows[0]


def refunded_total(filters: dict) -> float:
	return flt(
		sum(
			flt(r.amount)
			for r in frappe.get_all(
				"Refund Record",
				filters={"docstatus": 1, "status": ("!=", "Failed"), **filters},
				fields=["amount"],
			)
		),
		2,
	)


def create_refund(
	name: str, amount: float | None = None, refund_method: str | None = None, reason: str | None = None
) -> dict:
	"""Refund for an inspected return (default: what the accepted items are worth)."""
	doc = _get(name, ("Inspected",), "refund")
	still = flt(flt(doc.refund_amount) - refunded_total({"return_request": doc.name}), 2)
	amount = flt(amount if amount not in (None, "") else still, 2)
	if amount <= 0:
		frappe.throw(_("Refund amount must be greater than 0"))
	if amount > still + 0.001:
		frappe.throw(_("Refund cannot exceed {0} for the accepted items").format(still))
	payment = _refundable_payment(doc.sales_order)
	refund = _new_refund(
		doc.sales_order, payment, amount, refund_method, reason or doc.reason_category, doc.name
	)
	_set_status(doc, "Refund Initiated", f"{refund} for {amount}")
	return {"status": doc.status, "refund": refund, "amount": amount}


def _new_refund(order, payment, amount, refund_method, reason, return_request=None) -> str:
	method = refund_method or ("Bank Transfer" if payment.payment_method == "COD" else "Original Method")
	if method not in REFUND_METHODS:
		frappe.throw(_("Unknown refund method {0}").format(method))
	if method == "Original Method" and payment.payment_method == "COD":
		frappe.throw(_("Cash on delivery cannot be refunded to its original method; use a bank transfer"))
	r = frappe.get_doc(
		{
			"doctype": "Refund Record",
			"sales_order": order,
			"return_request": return_request,
			"payment_record": payment.name,
			"amount": amount,
			"refund_method": method,
			"reason": (reason or "")[:500] or None,
		}
	)
	r.flags.ignore_permissions = True
	r.insert()  # controller: never more than the payment's refundable balance
	r.submit()
	audit.log("Create", "Refund Record", r.name, remarks=f"{amount} for {order}")
	return r.name


def refund_cancelled_order(order: str, reason: str | None = None):
	"""Cancelled order with money already captured: a pending refund for the rest of each payment."""
	for p in frappe.get_all(
		"Payment Record",
		filters={"sales_order": order, "docstatus": 1, "status": ("in", ("Captured", "Partially Refunded"))},
		fields=["name", "amount", "payment_method"],
	):
		left = flt(flt(p.amount) - refunded_total({"payment_record": p.name}), 2)
		if left > 0:
			_new_refund(order, p, left, None, reason or "Order cancelled")


def _get_refund(refund: str, action: str):
	doc = frappe.get_doc("Refund Record", refund, for_update=True)
	if doc.docstatus != 1 or doc.status != "Pending":
		frappe.throw(
			_("Cannot {0} a refund that is {1}").format(action, _(doc.status)), InvalidTransitionError
		)
	return doc


def process_refund(
	refund: str, utr_reference: str | None = None, gateway_refund_id: str | None = None
) -> dict:
	"""Money has left: record the bank / gateway reference and settle payment, return and order."""
	doc = _get_refund(refund, "complete")
	utr = (utr_reference or "").strip()[:140]
	gateway_id = (gateway_refund_id or "").strip()[:140]
	if doc.refund_method == "Bank Transfer" and not utr:
		frappe.throw(_("Enter the bank transfer reference (UTR)"))
	if doc.refund_method == "Original Method" and not gateway_id:
		frappe.throw(_("Enter the gateway refund id"))
	doc.db_set(
		{
			"status": "Processed",
			"processed_on": now_datetime(),
			"utr_reference": utr or None,
			"gateway_refund_id": gateway_id or None,
		}
	)
	_settle_payment(doc.payment_record)
	_settle_order_payment(doc.sales_order)
	if doc.return_request:
		ret = frappe.get_doc("Return Request", doc.return_request, for_update=True)
		done = refunded_total({"return_request": ret.name, "status": "Processed"})
		if ret.status == "Refund Initiated" and done >= flt(ret.refund_amount) - 0.001:
			_set_status(ret, "Closed", f"refunded {done}")
	_maybe_refunded(doc.sales_order)
	audit.log("Status Change", "Refund Record", doc.name, changes=[{"field": "status", "to": "Processed"}])
	return {"status": "Processed"}


def fail_refund(refund: str, reason: str) -> dict:
	reason = (reason or "").strip()
	if len(reason) < 3:
		frappe.throw(_("Say why the refund failed"))
	doc = _get_refund(refund, "fail")
	doc.db_set({"status": "Failed", "reason": f"{doc.reason or ''}\nFailed: {reason}".strip()[:1000]})
	if doc.return_request:
		ret = frappe.get_doc("Return Request", doc.return_request, for_update=True)
		if ret.status == "Refund Initiated":
			_set_status(ret, "Inspected", f"refund {doc.name} failed: {reason}")
	audit.log(
		"Status Change",
		"Refund Record",
		doc.name,
		changes=[{"field": "status", "to": "Failed"}],
		remarks=reason,
	)
	return {"status": "Failed"}


def _settle_payment(payment: str):
	p = frappe.db.get_value("Payment Record", payment, ["amount", "status"], as_dict=True)
	done = refunded_total({"payment_record": payment, "status": "Processed"})
	status = "Refunded" if done >= flt(p.amount) - 0.001 else "Partially Refunded"
	frappe.db.set_value("Payment Record", payment, "status", status)


def _settle_order_payment(order: str):
	paid = sum(
		flt(p.amount)
		for p in frappe.get_all(
			"Payment Record",
			filters={
				"sales_order": order,
				"docstatus": 1,
				"status": ("in", ("Captured", "Partially Refunded", "Refunded")),
			},
			fields=["amount"],
		)
	)
	done = refunded_total({"sales_order": order, "status": "Processed"})
	if done <= 0:
		return
	frappe.db.set_value(
		"Sales Order", order, "payment_status", "Refunded" if done >= paid - 0.001 else "Partially Refunded"
	)


def _maybe_refunded(order: str):
	"""Returned: every inspected return is fully refunded. Cancelled: every payment refunded."""
	status = frappe.db.get_value("Sales Order", order, "status")
	if status == "Returned":
		if frappe.db.exists("Return Request", {"sales_order": order, "status": ("in", OPEN)}):
			return
		owed = sum(
			flt(r.refund_amount)
			for r in frappe.get_all(
				"Return Request",
				filters={"sales_order": order, "resolution": "Refund"},
				fields=["refund_amount"],
			)
		)
		done = refunded_total({"sales_order": order, "status": "Processed", "return_request": ("is", "set")})
		if owed > 0 and done >= owed - 0.001:
			osm.transition(order, "Refunded", source="Admin", reason="Return refunded")
	elif status == "Cancelled":
		if frappe.db.get_value("Sales Order", order, "payment_status") == "Refunded":
			osm.transition(order, "Refunded", source="Admin", reason="Payment refunded after cancellation")


# ---------------------------------------------------------------- read model


def customer_view(order: str) -> list[dict]:
	"""Returns on an order as the customer may see them (no inspection notes or internal refs)."""
	out = []
	for r in frappe.get_all(
		"Return Request",
		filters={"sales_order": order},
		fields=[
			"name",
			"status",
			"creation",
			"reason_category",
			"resolution",
			"rejection_reason",
			"refund_amount",
			"return_shipment",
		],
		order_by="creation desc",
	):
		items = frappe.get_all(
			"Return Request Item",
			filters={"parent": r.name, "parenttype": "Return Request"},
			fields=["sales_order_item", "qty", "accepted_qty", "received_qty"],
			order_by="idx",
		)
		refunds = frappe.get_all(
			"Refund Record",
			filters={"return_request": r.name, "docstatus": 1},
			fields=["amount", "status", "processed_on", "refund_method"],
			order_by="creation desc",
		)
		pickup = (
			frappe.db.get_value(
				"Shipment",
				r.return_shipment,
				["carrier", "tracking_number", "tracking_url", "status"],
				as_dict=True,
			)
			if r.return_shipment
			else None
		)
		out.append(
			{
				"id": r.name,
				"status": r.status,
				"requested_on": r.creation,
				"reason": r.reason_category,
				"resolution": r.resolution,
				"rejection_reason": r.rejection_reason if r.status in ("Rejected", "Closed") else None,
				"refund_amount": flt(r.refund_amount) or None,
				"refunds": [
					{
						"amount": flt(x.amount),
						"status": x.status,
						"processed_on": x.processed_on,
						"method": x.refund_method,
					}
					for x in refunds
				],
				"pickup": pickup,
				"items": [
					{
						"id": i.sales_order_item,
						"qty": cint(i.qty),
						"received_qty": cint(i.received_qty),
						"accepted_qty": cint(i.accepted_qty),
					}
					for i in items
				],
			}
		)
	return out
