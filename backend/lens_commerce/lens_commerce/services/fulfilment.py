"""Order fulfilment: the router, own-stock / warehouse fulfilment lifecycle, customer shipments and
order status aggregation (docs/06-workflows.md §6.3 and §6.5).

- route_order: own stock first (FEFO reservations become From Stock fulfilments, one per warehouse),
  every line not covered goes to the best supplier (services/purchasing.py).
- pack / ship: own-stock and Via Warehouse fulfilments leave the warehouse as a Warehouse to Customer
  shipment; Direct Supplier Ship fulfilments are shipped by the supplier (purchasing.add_dispatch).
- update_shipment: courier progress; delivery sells the fulfilment's reserved stock.
- recompute_order_status: the order follows its least advanced fulfilment and only moves forward
  (except Purchase Order Created -> Supplier Assigned when a PO is rejected and re-routed).

All functions act with ignore_permissions; callers (api.v1.admin / supplier / orders) check access.
"""

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, getdate, now_datetime
from frappe.utils.data import sha256_hash

from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import allocation, audit, purchasing
from lens_commerce.services import order_state_machine as osm
from lens_commerce.utils.allocation_checks import fulfilled_qty_by_item

ROUTABLE = ("Processing", "Supplier Assigned", "Purchase Order Created", "Confirmed")
CHAIN = (
	"Processing",
	"Supplier Assigned",
	"Purchase Order Created",
	"Confirmed",
	"Dispatched",
	"Shipped",
	"Delivered",
)
LEVEL = {s: i for i, s in enumerate(CHAIN)}
CUSTOMER_LEGS = ("Supplier to Customer", "Warehouse to Customer")
SHIPMENT_FLOW = ("Created", "Dispatched", "In Transit", "Out for Delivery", "Delivered")
SHIPMENT_PROBLEMS = ("Delivery Failed", "RTO", "Lost")
SHIPMENT_TERMINAL = ("Delivered", "RTO", "Lost")
MOVING = ("In Transit", "Out for Delivery", "Delivery Failed", "Delivered")
REASONS = {
	"Supplier Assigned": "Order routed",
	"Purchase Order Created": "Purchase orders sent to suppliers",
	"Confirmed": "All items confirmed",
	"Dispatched": "All items dispatched",
	"Shipped": "All shipments in transit",
	"Delivered": "All shipments delivered",
}


# ---------------------------------------------------------------- router


def route_order(order: str, source: str = "System") -> dict:
	"""Assign every open line of an order: own stock first, then suppliers. Safe to run again."""
	so = frappe.db.get_value("Sales Order", order, ["status", "docstatus"], as_dict=True, for_update=True)
	if not so or so.docstatus != 1:
		frappe.throw(_("Order {0} is not submitted").format(order))
	if so.status not in ROUTABLE:
		frappe.throw(_("An order that is {0} cannot be routed").format(_(so.status)), InvalidTransitionError)
	_top_up(order)
	own = _own_fulfilments(order)
	result = purchasing.create_supplier_orders(order, reason="Routed", recompute=False)
	set_method(order)
	status = recompute_order_status(order, source=source)
	if own:
		audit.log("Create", "Sales Order", order, remarks=f"Own-stock fulfilments {', '.join(own)}")
	return {"own_fulfilments": own, **result, "status": status}


def _top_up(order: str):
	"""Stock that arrived since checkout covers what is still open before any supplier is asked."""
	for line in sorted(purchasing.shortfall(order), key=lambda ln: (ln["variant"], ln["item"])):
		got = allocation.reserve(line["variant"], line["qty"], "Sales Order", order, line["item"])
		if sum(r.qty for r in got) >= line["qty"]:
			frappe.db.set_value("Sales Order Item", line["item"], "item_status", "Reserved")


def _own_in_fulfilments(order: str) -> dict[tuple[str, str], int]:
	"""Qty per (Sales Order Item, Stock Batch) already in live own-stock fulfilments."""
	rows = frappe.db.sql(
		"""
		select fi.sales_order_item, fi.stock_batch, sum(fi.qty)
		from `tabFulfilment Item` fi
		join `tabFulfilment` f on f.name = fi.parent and fi.parenttype = 'Fulfilment'
		where f.sales_order = %s and f.source_type = 'Own Stock' and f.status != 'Cancelled'
		group by fi.sales_order_item, fi.stock_batch
		""",
		order,
	)
	return {(item, batch): cint(qty) for item, batch, qty in rows}


def _order_po_batches(order: str) -> set[str]:
	"""Batches received for this order's Back-to-Back POs: they belong to the supplier fulfilment."""
	pos = frappe.get_all("Purchase Order", filters={"sales_order": order, "docstatus": 1}, pluck="name")
	if not pos:
		return set()
	return set(frappe.get_all("Stock Batch", filters={"purchase_order": ("in", pos)}, pluck="name"))


def _own_fulfilments(order: str) -> list[str]:
	assigned = purchasing.supplier_assigned(order)
	in_own = _own_in_fulfilments(order)
	own_total: dict[str, int] = {}
	for (item, _batch), qty in in_own.items():
		own_total[item] = own_total.get(item, 0) + qty
	need = {
		r.name: cint(r.qty) - assigned.get(r.name, 0) - own_total.get(r.name, 0)
		for r in frappe.get_all(
			"Sales Order Item",
			filters={"parent": order, "parenttype": "Sales Order", "item_status": ("!=", "Cancelled")},
			fields=["name", "qty"],
		)
	}
	skip = _order_po_batches(order)
	by_wh: dict[str, list[dict]] = {}
	for res in allocation.reserved_rows("Sales Order", order):
		item = res.reference_row
		if res.stock_batch in skip or need.get(item, 0) <= 0:
			continue
		take = min(need[item], cint(res.qty) - in_own.get((item, res.stock_batch), 0))
		if take <= 0:
			continue
		need[item] -= take
		b = frappe.db.get_value(
			"Stock Batch", res.stock_batch, ["warehouse", "product_variant", "expiry_date"], as_dict=True
		)
		by_wh.setdefault(b.warehouse, []).append(
			{
				"sales_order_item": item,
				"product_variant": b.product_variant,
				"qty": take,
				"stock_batch": res.stock_batch,
				"expiry_date": b.expiry_date,
			}
		)
	created = []
	for wh, items in sorted(by_wh.items()):
		ful = frappe.get_doc(
			{
				"doctype": "Fulfilment",
				"sales_order": order,
				"source_type": "Own Stock",
				"warehouse": wh,
				"fulfilment_method": "From Stock",
				"status": "Confirmed",
				"items": items,
			}
		).insert(ignore_permissions=True)
		for it in items:
			frappe.db.set_value("Sales Order Item", it["sales_order_item"], "fulfilment", ful.name)
		created.append(ful.name)
	return created


def set_method(order: str):
	methods = set(
		frappe.get_all(
			"Fulfilment",
			filters={"sales_order": order, "status": ("!=", "Cancelled")},
			pluck="fulfilment_method",
		)
	)
	label = {"From Stock": "From Stock", "Direct Supplier Ship": "Direct", "Via Warehouse": "Via Warehouse"}
	value = "Mixed" if len(methods) > 1 else label.get(next(iter(methods)), "") if methods else ""
	frappe.db.set_value("Sales Order", order, "fulfilment_method", value)


def route_waiting_orders():
	"""Scheduler fallback: Processing orders that were never routed (e.g. the routing job was lost)."""
	for order in frappe.db.sql_list(
		"""
		select so.name from `tabSales Order` so
		where so.docstatus = 1 and so.status = 'Processing'
			and not exists (select 1 from `tabFulfilment` f where f.sales_order = so.name)
		order by so.creation limit 50
		"""
	):
		key = f"lc:route-attempt:{order}"
		if frappe.cache.get_value(key):
			continue  # tried recently; unassigned lines are flagged on the order for staff
		try:
			route_order(order)
			frappe.db.commit()  # nosemgrep: each order is its own unit of work in this job
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title=f"Lens Commerce: routing {order} failed")
		frappe.cache.set_value(key, 1, expires_in_sec=6 * 3600)


def route_order_job(order: str):
	"""Background job enqueued when an order reaches Processing."""
	if frappe.db.get_value("Sales Order", order, "status") != "Processing":
		return
	route_order(order)


# ---------------------------------------------------------------- warehouse lifecycle


def _get_fulfilment(name: str):
	f = frappe.get_doc("Fulfilment", name, for_update=True)
	status = frappe.db.get_value("Sales Order", f.sales_order, "status")
	if status not in (*ROUTABLE, "Dispatched", "Shipped"):
		frappe.throw(
			_("Order {0} is {1}; its fulfilments cannot change").format(f.sales_order, _(status)),
			InvalidTransitionError,
		)
	return f


def _reserved_by_item(order: str) -> dict[str, int]:
	out: dict[str, int] = {}
	for r in allocation.reserved_rows("Sales Order", order):
		out[r.reference_row] = out.get(r.reference_row, 0) + cint(r.qty)
	return out


def pack(fulfilment: str) -> dict:
	"""Warehouse has picked and packed the goods (own stock, or supplier goods received for the order)."""
	f = _get_fulfilment(fulfilment)
	if f.fulfilment_method == "Direct Supplier Ship":
		frappe.throw(_("The supplier ships this fulfilment directly"), InvalidTransitionError)
	allowed = ("Pending", "Confirmed") if f.source_type == "Own Stock" else ("Received at Warehouse",)
	if f.status not in allowed:
		frappe.throw(_("Cannot pack a fulfilment that is {0}").format(_(f.status)), InvalidTransitionError)
	held = _reserved_by_item(f.sales_order)
	for row in f.items:
		if held.get(row.sales_order_item, 0) < cint(row.qty):
			frappe.throw(
				_("Row {0}: stock is no longer reserved for this line; re-route the order").format(row.idx)
			)
	frappe.db.set_value("Fulfilment", f.name, "status", "Packed")
	audit.log(
		"Status Change", "Fulfilment", f.name, changes=[{"field": "status", "from": f.status, "to": "Packed"}]
	)
	return {"status": "Packed"}


def ship(
	fulfilment: str,
	carrier: str,
	tracking_number: str,
	idempotency_key: str,
	tracking_url: str | None = None,
	expected_delivery: str | None = None,
) -> dict:
	"""Packed goods leave the warehouse: Warehouse to Customer shipment."""
	if not idempotency_key or len(str(idempotency_key)) < 8:
		frappe.throw(_("A dispatch reference (idempotency key) is required"))
	key = sha256_hash(f"{fulfilment}:{idempotency_key}")[:40]
	existing = frappe.db.get_value("Shipment", {"idempotency_key": key}, "name")
	if existing:
		return {"shipment": existing, "created": False}
	f = _get_fulfilment(fulfilment)
	if f.status != "Packed":
		frappe.throw(_("Pack the fulfilment before shipping it"), InvalidTransitionError)
	carrier, tracking_number = (carrier or "").strip(), (tracking_number or "").strip()
	if not carrier or not tracking_number:
		frappe.throw(_("Carrier and tracking number are required"))
	if expected_delivery and getdate(expected_delivery) < getdate():
		frappe.throw(_("Expected delivery cannot be in the past"))
	now = now_datetime()
	shipment = frappe.get_doc(
		{
			"doctype": "Shipment",
			"fulfilment": f.name,
			"sales_order": f.sales_order,
			"leg": "Warehouse to Customer",
			"status": "Dispatched",
			"carrier": carrier[:140],
			"tracking_number": tracking_number[:140],
			"tracking_url": (tracking_url or "").strip()[:500] or None,
			"dispatched_on": now,
			"expected_delivery": expected_delivery or None,
			"idempotency_key": key,
			"tracking_events": [{"event_time": now, "status": "Dispatched", "source": "Manual"}],
		}
	).insert(ignore_permissions=True)
	frappe.db.set_value("Fulfilment", f.name, "status", "Shipped")
	for row in f.items:
		frappe.db.set_value("Sales Order Item", row.sales_order_item, "item_status", "Dispatched")
	audit.log("Create", "Shipment", shipment.name, remarks=f"Shipped {f.name}")
	return {"shipment": shipment.name, "created": True, "status": recompute_order_status(f.sales_order)}


# ---------------------------------------------------------------- shipments


def update_shipment(
	shipment: str,
	status: str,
	location: str | None = None,
	remarks: str | None = None,
	event_time=None,
	source: str = "Manual",
	allowed: tuple[str, ...] | None = None,
) -> dict:
	"""Courier progress on a shipment (manual, supplier or courier webhook)."""
	doc = frappe.get_doc("Shipment", shipment, for_update=True)
	if status not in SHIPMENT_FLOW + SHIPMENT_PROBLEMS or (allowed and status not in allowed):
		frappe.throw(_("Unknown shipment status {0}").format(status))
	if doc.leg not in CUSTOMER_LEGS and status == "Delivered":
		frappe.throw(
			_("Inbound shipments complete when the goods are received at the warehouse"),
			InvalidTransitionError,
		)
	at = get_datetime(event_time) if event_time else now_datetime()
	if at > now_datetime():
		frappe.throw(_("Tracking events cannot be in the future"))
	latest = max((get_datetime(e.event_time) for e in doc.tracking_events), default=None)
	late = latest is not None and at < latest  # an older scan arriving late: timeline only
	if doc.status in SHIPMENT_TERMINAL and not late:
		frappe.throw(_("Shipment {0} is already {1}").format(doc.name, _(doc.status)), InvalidTransitionError)
	cur = SHIPMENT_FLOW.index(doc.status) if doc.status in SHIPMENT_FLOW else 2
	if not late and status in SHIPMENT_FLOW and SHIPMENT_FLOW.index(status) < cur:
		frappe.throw(
			_("Shipment cannot go back from {0} to {1}").format(_(doc.status), _(status)),
			InvalidTransitionError,
		)
	doc.append(
		"tracking_events",
		{
			"event_time": at,
			"status": status,
			"location": (location or "").strip()[:140] or None,
			"remarks": (remarks or "").strip()[:500] or None,
			"source": source,
		},
	)
	before = doc.status
	if not late:
		doc.status = status
		if status != "Created" and not doc.dispatched_on:
			doc.dispatched_on = at
		if status == "Delivered":
			doc.delivered_on = at
	doc.save(ignore_permissions=True)  # the controller keeps events in time order
	audit.log(
		"Status Change", "Shipment", doc.name, changes=[{"field": "status", "from": before, "to": doc.status}]
	)
	order_status = None
	if doc.leg in CUSTOMER_LEGS:
		_sync_fulfilment(doc.fulfilment)
		order_status = recompute_order_status(
			doc.sales_order, source="Webhook" if source == "Courier Webhook" else "System"
		)
	return {"shipment": doc.name, "status": doc.status, "order_status": order_status, "late_event": late}


def _customer_shipments(fulfilment: str) -> list[str]:
	return frappe.get_all(
		"Shipment",
		filters={"fulfilment": fulfilment, "leg": ("in", CUSTOMER_LEGS), "status": ("!=", "Created")},
		pluck="status",
	)


def _fully_dispatched(f) -> bool:
	if f.fulfilment_method == "Direct Supplier Ship":
		return frappe.db.get_value("Purchase Order", f.purchase_order, "status") in (
			"Dispatched",
			"Received",
			"Closed",
		)
	return f.status in ("Shipped", "Delivered")


def _sync_fulfilment(name: str):
	"""Fulfilment follows its customer shipments; on delivery its reserved stock is sold."""
	f = frappe.get_doc("Fulfilment", name, for_update=True)
	if f.status in ("Delivered", "Cancelled"):
		return
	ships = _customer_shipments(f.name)
	if not ships or not _fully_dispatched(f):
		return
	if all(s == "Delivered" for s in ships):
		_sell(f)
		frappe.db.set_value("Fulfilment", f.name, "status", "Delivered")
		for row in f.items:
			frappe.db.set_value("Sales Order Item", row.sales_order_item, "item_status", "Delivered")
	elif all(s in MOVING for s in ships) and f.status != "Shipped":
		frappe.db.set_value("Fulfilment", f.name, "status", "Shipped")
		for row in f.items:
			frappe.db.set_value("Sales Order Item", row.sales_order_item, "item_status", "Dispatched")


def _sell(f):
	"""Reserved -> Sold for exactly this fulfilment's quantities (its own batches first)."""
	if f.fulfilment_method == "Direct Supplier Ship":
		return  # the supplier's stock, never ours
	prefer = {r.stock_batch for r in f.items if r.stock_batch}
	if f.purchase_order:
		prefer |= set(
			frappe.get_all("Stock Batch", filters={"purchase_order": f.purchase_order}, pluck="name")
		)
	want: dict[str, int] = {}
	for r in f.items:
		want[r.sales_order_item] = want.get(r.sales_order_item, 0) + cint(r.qty)
	rows = sorted(
		allocation.reserved_rows("Sales Order", f.sales_order),
		key=lambda r: (r.stock_batch not in prefer, r.stock_batch),
	)
	for r in rows:
		take = min(want.get(r.reference_row, 0), cint(r.qty))
		if take <= 0:
			continue
		allocation.move(
			r.stock_batch,
			take,
			"Reserved",
			"Sold",
			"Sale",
			"Sales Order",
			f.sales_order,
			r.reference_row,
			f"Delivered ({f.name})",
		)
		want[r.reference_row] -= take


def has_customer_shipment(order: str) -> bool:
	return bool(
		frappe.db.exists(
			"Shipment",
			{"sales_order": order, "leg": ("in", CUSTOMER_LEGS), "status": ("not in", ("Created", "RTO"))},
		)
	)


def cancel_for_order(order: str):
	"""Order cancelled: fulfilments that have not left for the customer are cancelled."""
	for name in frappe.get_all(
		"Fulfilment",
		filters={
			"sales_order": order,
			"status": ("in", ("Pending", "Confirmed", "Received at Warehouse", "Packed")),
		},
		pluck="name",
	):
		frappe.db.set_value("Fulfilment", name, "status", "Cancelled")


# ---------------------------------------------------------------- order status


def _level(f) -> int:
	if f.status == "Delivered":
		return LEVEL["Delivered"]
	ships = _customer_shipments(f.name)
	if ships:
		done = _fully_dispatched(f)
		if done and all(s == "Delivered" for s in ships):
			return LEVEL["Delivered"]
		if done and all(s in MOVING for s in ships):
			return LEVEL["Shipped"]
		return LEVEL["Dispatched"]
	if f.source_type == "Own Stock":
		return LEVEL["Confirmed"]
	return {"Pending": LEVEL["Supplier Assigned"], "PO Created": LEVEL["Purchase Order Created"]}.get(
		f.status, LEVEL["Confirmed"]
	)


def target_status(order: str) -> str:
	"""Where the order's fulfilments put it: Processing until every line is covered, then the least
	advanced fulfilment."""
	fuls = frappe.get_all(
		"Fulfilment",
		filters={"sales_order": order, "status": ("!=", "Cancelled")},
		fields=["name", "source_type", "fulfilment_method", "status", "purchase_order"],
	)
	if not fuls:
		return "Processing"
	covered = fulfilled_qty_by_item(order)
	for r in frappe.get_all(
		"Sales Order Item",
		filters={"parent": order, "parenttype": "Sales Order", "item_status": ("!=", "Cancelled")},
		fields=["name", "qty"],
	):
		if covered.get(r.name, 0) < cint(r.qty):
			return "Processing"
	return CHAIN[min(_level(f) for f in fuls)]


def recompute_order_status(order: str, source: str = "System", reason: str | None = None) -> str:
	"""Move the order to where its fulfilments are. Returns the (new) status."""
	status = frappe.db.get_value("Sales Order", order, "status", for_update=True)
	if status not in LEVEL:
		return status  # Rx states, cancelled, returns: not driven by fulfilments
	target = target_status(order)
	if LEVEL[target] < LEVEL[status]:
		if status == "Purchase Order Created" and LEVEL[target] < LEVEL["Purchase Order Created"]:
			osm.transition(
				order, "Supplier Assigned", source, reason or "Purchase order rejected; re-routing"
			)
			return "Supplier Assigned"
		return status
	has_po = bool(
		frappe.db.exists(
			"Purchase Order", {"sales_order": order, "docstatus": 1, "status": ("!=", "Cancelled")}
		)
	)
	for step in CHAIN[LEVEL[status] + 1 : LEVEL[target] + 1]:
		if step == "Purchase Order Created" and not has_po:
			continue  # all from own stock: Supplier Assigned -> Confirmed
		osm.transition(order, step, source, reason or REASONS[step])
		status = step
	return status


# ---------------------------------------------------------------- read model


def customer_shipments(order: str) -> list[dict]:
	"""What the customer may see of the shipments to them (no supplier, PO or warehouse)."""
	out = []
	for s in frappe.get_all(
		"Shipment",
		filters={"sales_order": order, "leg": ("in", CUSTOMER_LEGS), "status": ("!=", "Created")},
		fields=[
			"name",
			"fulfilment",
			"status",
			"carrier",
			"tracking_number",
			"tracking_url",
			"dispatched_on",
			"expected_delivery",
			"delivered_on",
		],
		order_by="creation asc",
	):
		events = frappe.get_all(
			"Shipment Tracking Event",
			filters={"parent": s.name, "parenttype": "Shipment"},
			fields=["event_time", "status", "location"],
			order_by="event_time asc, idx asc",
		)
		items = frappe.get_all(
			"Fulfilment Item",
			filters={"parent": s.fulfilment, "parenttype": "Fulfilment"},
			fields=["sales_order_item", "qty"],
		)
		out.append(
			{
				"id": s.name,
				"status": s.status,
				"carrier": s.carrier,
				"tracking_number": s.tracking_number,
				"tracking_url": s.tracking_url,
				"dispatched_on": s.dispatched_on,
				"expected_delivery": s.expected_delivery,
				"delivered_on": s.delivered_on,
				"items": [{"id": i.sales_order_item, "qty": cint(i.qty)} for i in items],
				"events": [{"at": e.event_time, "status": e.status, "location": e.location} for e in events],
			}
		)
	return out
