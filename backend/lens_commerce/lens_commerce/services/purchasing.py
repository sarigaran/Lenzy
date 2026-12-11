"""Supplier purchasing: supplier choice, purchase orders, supplier confirm/reject/dispatch, re-routing.

Phase 8 covers the supplier side of an order: lines that own stock does not cover get a Supplier
Fulfilment + Purchase Order with the best licensed supplier. A rejection (or the unconfirmed part of
a partial confirmation) is re-routed to the next supplier that has not refused the line. The order
router (own stock first) and order status aggregation live in services/fulfilment.py.

All functions here act with ignore_permissions; callers (api.v1.supplier / admin) check access.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, now_datetime, today
from frappe.utils.data import sha256_hash

from lens_commerce.exceptions import InvalidTransitionError, LensCommerceError
from lens_commerce.services import audit
from lens_commerce.suppliers.doctype.supplier.supplier import assert_supplier_can_supply

OPEN_PO = ("Sent", "Confirmed", "Partially Confirmed")
DISPATCHABLE_PO = ("Confirmed", "Partially Confirmed")
ACTIVE_ORDER = ("Processing", "Supplier Assigned", "Purchase Order Created", "Confirmed")
SLA_HOURS = 24


class NoSupplierError(LensCommerceError):
	http_status_code = 409


# ---------------------------------------------------------------- supplier choice


def candidates(product_variant: str, qty: int, exclude: set[str] | frozenset = frozenset()) -> list[dict]:
	"""Suppliers able to supply `qty` of a variant, best first (one row per supplier).

	Order: variant-specific listing before whole-product listing, priority (1 = preferred, blank last),
	cost, lead time. Inactive suppliers and expired medical-device licences are never returned.
	"""
	rows = frappe.db.sql(
		"""
		select sp.name as supplier_product, sp.supplier, sp.supplier_sku, sp.cost_price,
			ifnull(nullif(sp.lead_time_days, 0), s.default_lead_time_days) as lead_time_days,
			sp.supports_direct_ship, s.supports_direct_shipping
		from `tabSupplier Product` sp
		join `tabSupplier` s on s.name = sp.supplier
		join `tabProduct Variant` v on v.name = %(variant)s
		where sp.product = v.product
			and (sp.product_variant = v.name or ifnull(sp.product_variant, '') = '')
			and sp.is_active = 1
			and (sp.availability_status = 'In Stock'
				or (sp.availability_status = 'Limited' and ifnull(sp.available_qty, 0) >= %(qty)s))
			and s.is_active = 1 and s.license_valid_till >= curdate()
		order by (sp.product_variant = v.name) desc,
			case when ifnull(sp.priority, 0) = 0 then 999 else sp.priority end,
			sp.cost_price, ifnull(nullif(sp.lead_time_days, 0), s.default_lead_time_days)
		""",
		{"variant": product_variant, "qty": cint(qty)},
		as_dict=True,
	)
	seen, out = set(), []
	for r in rows:
		if r.supplier in exclude or r.supplier in seen:
			continue
		seen.add(r.supplier)
		out.append(r)
	return out


def _settings():
	return frappe.get_cached_doc("Lens Commerce Settings")


def receiving_warehouse() -> str:
	wh = frappe.db.get_value(
		"Warehouse", {"warehouse_type": "Business", "is_active": 1}, "name", order_by="creation asc"
	)
	if not wh:
		frappe.throw(_("No active business warehouse to receive supplier goods"))
	return wh


def _method(c) -> str:
	direct = (
		_settings().allow_direct_supplier_shipping and c.supports_direct_shipping and c.supports_direct_ship
	)
	return "Direct Supplier Ship" if direct else "Via Warehouse"


# ---------------------------------------------------------------- order shortfall


def own_allocated(order: str) -> dict[str, int]:
	"""Own-stock qty reserved (or already sold) per Sales Order Item."""
	rows = frappe.db.sql(
		"""
		select reference_row,
			sum(case movement_type when 'Reservation' then qty when 'Reservation Release' then -qty else 0 end)
		from `tabStock Movement`
		where reference_doctype = 'Sales Order' and reference_name = %s
			and movement_type in ('Reservation', 'Reservation Release')
		group by reference_row
		""",
		order,
	)
	return {row: cint(qty) for row, qty in rows}


def supplier_assigned(order: str) -> dict[str, int]:
	"""Qty per Sales Order Item covered by live (not cancelled) supplier fulfilments."""
	rows = frappe.db.sql(
		"""
		select fi.sales_order_item, sum(fi.qty)
		from `tabFulfilment Item` fi
		join `tabFulfilment` f on f.name = fi.parent and fi.parenttype = 'Fulfilment'
		where f.sales_order = %s and f.source_type = 'Supplier' and f.status != 'Cancelled'
		group by fi.sales_order_item
		""",
		order,
	)
	return {row: cint(qty) for row, qty in rows}


def refused_by(order: str) -> dict[str, set[str]]:
	"""Suppliers that rejected (or did not confirm) each Sales Order Item."""
	out: dict[str, set[str]] = {}
	for r in frappe.db.sql(
		"""
		select poi.sales_order_item, po.supplier, po.status, poi.qty, poi.confirmed_qty
		from `tabPurchase Order Item` poi
		join `tabPurchase Order` po on po.name = poi.parent and poi.parenttype = 'Purchase Order'
		where po.sales_order = %s and po.docstatus = 1
			and po.status not in ('Draft', 'Sent', 'Cancelled')
		""",
		order,
		as_dict=True,
	):
		if r.status == "Rejected" or cint(r.confirmed_qty) < cint(r.qty):
			out.setdefault(r.sales_order_item, set()).add(r.supplier)
	return out


def shortfall(order: str) -> list[dict]:
	"""Lines (Sales Order Item, variant, qty) that neither own stock nor a live PO covers."""
	own, assigned = own_allocated(order), supplier_assigned(order)
	out = []
	for row in frappe.get_all(
		"Sales Order Item",
		filters={"parent": order, "parenttype": "Sales Order", "item_status": ("!=", "Cancelled")},
		fields=["name", "product_variant", "qty"],
		order_by="idx",
	):
		missing = cint(row.qty) - own.get(row.name, 0) - assigned.get(row.name, 0)
		if missing > 0:
			out.append({"item": row.name, "variant": row.product_variant, "qty": missing})
	return out


# ---------------------------------------------------------------- purchase orders


def create_supplier_orders(order: str, reason: str | None = None, recompute: bool = True) -> dict:
	"""Raise POs for every uncovered line of `order`. Returns {"purchase_orders": [...], "unassigned": [...]}."""
	so = frappe.db.get_value("Sales Order", order, ["status", "docstatus"], as_dict=True, for_update=True)
	if not so or so.docstatus != 1:
		frappe.throw(_("Order {0} is not submitted").format(order))
	if so.status not in ACTIVE_ORDER:
		frappe.throw(
			_("Purchase orders cannot be raised while the order is {0}").format(_(so.status)),
			InvalidTransitionError,
		)

	refused = refused_by(order)
	groups: dict[tuple[str, str], list[dict]] = {}
	unassigned = []
	for line in shortfall(order):
		options = candidates(line["variant"], line["qty"], exclude=refused.get(line["item"], set()))
		if not options:
			unassigned.append(line)
			continue
		best = options[0]
		groups.setdefault((best.supplier, _method(best)), []).append({**line, "candidate": best})

	created = [_raise_po(order, supplier, method, lines) for (supplier, method), lines in groups.items()]
	if unassigned:
		_flag_unassigned(order, unassigned)
	if created:
		audit.log(
			"Create",
			"Sales Order",
			order,
			remarks=f"Purchase orders {', '.join(created)}" + (f" ({reason})" if reason else ""),
		)
	if recompute:
		_recompute(order)
	return {"purchase_orders": created, "unassigned": unassigned}


def _recompute(order: str | None):
	if not order:
		return
	from lens_commerce.services import fulfilment

	fulfilment.set_method(order)
	fulfilment.recompute_order_status(order)


def _raise_po(order: str, supplier: str, method: str, lines: list[dict]) -> str:
	assert_supplier_can_supply(supplier)
	via_wh = method == "Via Warehouse"
	warehouse = receiving_warehouse() if via_wh else None
	ful = frappe.get_doc(
		{
			"doctype": "Fulfilment",
			"sales_order": order,
			"source_type": "Supplier",
			"supplier": supplier,
			"fulfilment_method": method,
			"warehouse": warehouse,
			"status": "Pending",
			"items": [
				{"sales_order_item": ln["item"], "product_variant": ln["variant"], "qty": ln["qty"]}
				for ln in lines
			],
		}
	)
	ful.insert(ignore_permissions=True)
	po = frappe.get_doc(
		{
			"doctype": "Purchase Order",
			"supplier": supplier,
			"po_type": "Back-to-Back" if via_wh else "Drop Ship",
			"order_date": today(),
			"sales_order": order,
			"fulfilment": ful.name,
			"ship_to_type": "Warehouse" if via_wh else "Customer",
			"ship_to_warehouse": warehouse,
			"items": [
				{
					"product_variant": ln["variant"],
					"supplier_sku": ln["candidate"].supplier_sku,
					"sales_order_item": ln["item"],
					"qty": ln["qty"],
					"unit_cost": ln["candidate"].cost_price,
				}
				for ln in lines
			],
		}
	)
	po.flags.ignore_permissions = True
	po.insert()
	po.submit()
	ful.db_set({"purchase_order": po.name, "status": "PO Created"})
	for ln in lines:
		frappe.db.set_value(
			"Sales Order Item",
			ln["item"],
			{"fulfilment": ful.name, "assigned_supplier": supplier, "item_status": "Ordered"},
		)
	notify_supplier(po.name, "new")
	return po.name


def _flag_unassigned(order: str, lines: list[dict]):
	"""No supplier left for some lines: leave a visible note for the order team."""
	skus = ", ".join(
		f"{frappe.db.get_value('Product Variant', ln['variant'], 'sku')} x{ln['qty']}" for ln in lines
	)
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Info",
			"reference_doctype": "Sales Order",
			"reference_name": order,
			"content": _("No supplier available for: {0}. Source manually or cancel these lines.").format(
				skus
			),
		}
	).insert(ignore_permissions=True)


def _get_po(po: str, statuses: tuple[str, ...], action: str):
	doc = frappe.get_doc("Purchase Order", po, for_update=True)
	if doc.docstatus != 1 or doc.status not in statuses:
		frappe.throw(
			_("Cannot {0} a purchase order that is {1}").format(action, _(doc.status)), InvalidTransitionError
		)
	return doc


def _save(doc):
	doc.flags.ignore_permissions = True
	doc.flags.via_purchasing = True
	doc.save()


def confirm(
	po: str,
	lines: list[dict] | None = None,
	supplier_reference: str | None = None,
	expected_dispatch_date: str | None = None,
) -> dict:
	"""Supplier confirms all lines, or per line {item, confirmed_qty}. Unconfirmed qty is re-routed."""
	doc = _get_po(po, ("Sent",), "confirm")
	by_row = {str(ln.get("item")): cint(ln.get("confirmed_qty")) for ln in (lines or [])}
	unknown = set(by_row) - {r.name for r in doc.items}
	if unknown:
		frappe.throw(_("Unknown purchase order line {0}").format(", ".join(sorted(unknown))))
	if expected_dispatch_date and getdate(expected_dispatch_date) < getdate(today()):
		frappe.throw(_("Expected dispatch date cannot be in the past"))
	for row in doc.items:
		row.confirmed_qty = by_row.get(row.name, cint(row.qty)) if lines else cint(row.qty)
	total = sum(cint(r.confirmed_qty) for r in doc.items)
	if total <= 0:
		frappe.throw(_("Confirm at least one unit, or reject the purchase order"))
	partial = any(cint(r.confirmed_qty) < cint(r.qty) for r in doc.items)
	doc.status = "Partially Confirmed" if partial else "Confirmed"
	doc.supplier_reference = (supplier_reference or "").strip()[:140] or doc.supplier_reference
	doc.expected_dispatch_date = expected_dispatch_date or doc.expected_dispatch_date
	doc.confirmed_on = today()
	_save(doc)

	rerouted = {}
	if doc.fulfilment:
		ful = frappe.get_doc("Fulfilment", doc.fulfilment, for_update=True)
		confirmed = {r.sales_order_item: cint(r.confirmed_qty) for r in doc.items}
		ful.items = [r for r in ful.items if confirmed.get(r.sales_order_item, 0) > 0]
		for r in ful.items:
			r.qty = confirmed[r.sales_order_item]
		ful.status = "Confirmed"
		ful.save(ignore_permissions=True)
		for r in doc.items:
			if not cint(r.confirmed_qty) and r.sales_order_item:
				frappe.db.set_value(
					"Sales Order Item",
					r.sales_order_item,
					{"fulfilment": None, "assigned_supplier": None, "item_status": "Pending"},
				)
		if partial and doc.sales_order:
			rerouted = _reroute(doc.sales_order, f"{po} partially confirmed")
	audit.log(
		"Status Change", "Purchase Order", po, changes=[{"field": "status", "from": "Sent", "to": doc.status}]
	)
	_recompute(doc.sales_order)
	return {"status": doc.status, **rerouted}


def reject(po: str, reason: str) -> dict:
	reason = (reason or "").strip()
	if len(reason) < 3:
		frappe.throw(_("Give a reason for rejecting the purchase order"))
	doc = _get_po(po, ("Sent",), "reject")
	doc.status = "Rejected"
	doc.rejection_reason = reason[:500]
	_save(doc)
	if doc.fulfilment:
		frappe.db.set_value("Fulfilment", doc.fulfilment, "status", "Cancelled")
	for r in doc.items:
		if r.sales_order_item:
			frappe.db.set_value(
				"Sales Order Item",
				r.sales_order_item,
				{"fulfilment": None, "assigned_supplier": None, "item_status": "Pending"},
			)
	audit.log(
		"Status Change",
		"Purchase Order",
		po,
		changes=[{"field": "status", "from": "Sent", "to": "Rejected"}],
		remarks=reason,
	)
	out = {"status": "Rejected"}
	if doc.sales_order:
		out.update(_reroute(doc.sales_order, f"{po} rejected"))
		_recompute(doc.sales_order)
	return out


def _reroute(order: str, reason: str) -> dict:
	if frappe.db.get_value("Sales Order", order, "status") not in ACTIVE_ORDER:
		return {"rerouted_to": [], "unassigned": []}
	result = create_supplier_orders(order, reason=reason, recompute=False)
	return {"rerouted_to": result["purchase_orders"], "unassigned": result["unassigned"]}


def add_dispatch(
	po: str,
	carrier: str,
	tracking_number: str,
	lines: list[dict],
	idempotency_key: str,
	tracking_url: str | None = None,
) -> dict:
	"""Supplier ships confirmed goods: lines [{item, qty, batch_no, manufacturing_date, expiry_date}]."""
	if not idempotency_key or len(str(idempotency_key)) < 8:
		frappe.throw(_("A dispatch reference (idempotency key) is required"))
	key = sha256_hash(f"{po}:{idempotency_key}")[:40]
	existing = frappe.db.get_value("Shipment", {"idempotency_key": key}, "name")
	if existing or frappe.cache.get_value(f"lc:po-dispatch:{key}"):
		return {"shipment": existing, "created": False}

	doc = _get_po(po, DISPATCHABLE_PO, "dispatch")
	carrier, tracking_number = (carrier or "").strip(), (tracking_number or "").strip()
	if not carrier or not tracking_number:
		frappe.throw(_("Carrier and tracking number are required"))
	if not lines:
		frappe.throw(_("Add at least one line to dispatch"))
	min_expiry = add_days(today(), cint(_settings().min_shelf_life_days))
	rows = {r.name: r for r in doc.items}
	for ln in lines:
		row = rows.get(str(ln.get("item")))
		if not row:
			frappe.throw(_("Unknown purchase order line {0}").format(ln.get("item")))
		qty = cint(ln.get("qty"))
		open_qty = cint(row.confirmed_qty) - cint(row.dispatched_qty)
		if not 0 < qty <= open_qty:
			frappe.throw(_("Row {0}: dispatch quantity must be between 1 and {1}").format(row.idx, open_qty))
		batch = (ln.get("batch_no") or "").strip()
		mfg, exp = ln.get("manufacturing_date"), ln.get("expiry_date")
		if not (batch and mfg and exp):
			frappe.throw(
				_("Row {0}: batch number, manufacturing and expiry dates are required").format(row.idx)
			)
		if getdate(mfg) > getdate(today()):
			frappe.throw(_("Row {0}: manufacturing date cannot be in the future").format(row.idx))
		if getdate(exp) < getdate(min_expiry):
			frappe.throw(
				_("Row {0}: batch {1} expires on {2}; lenses must be valid until at least {3}").format(
					row.idx, batch, exp, min_expiry
				)
			)
		row.dispatched_qty = cint(row.dispatched_qty) + qty
		row.batch_no, row.manufacturing_date, row.expiry_date = batch[:140], mfg, exp
	if all(cint(r.dispatched_qty) >= cint(r.confirmed_qty) for r in doc.items):
		doc.status = "Dispatched"
	_save(doc)

	drop_ship = doc.po_type == "Drop Ship"
	if not doc.fulfilment:
		# stock replenishment: no customer order, so no shipment record; keep the courier details on the PO
		note = f"Dispatched {today()} via {carrier[:60]} {tracking_number[:60]}"
		frappe.db.set_value("Purchase Order", doc.name, "notes", "\n".join(filter(None, [doc.notes, note])))
		frappe.db.after_commit.add(
			lambda: frappe.cache.set_value(f"lc:po-dispatch:{key}", 1, expires_in_sec=7 * 86400)
		)
		audit.log("Update", "Purchase Order", po, remarks=note)
		return {"shipment": None, "created": True, "status": doc.status}
	shipment = frappe.get_doc(
		{
			"doctype": "Shipment",
			"fulfilment": doc.fulfilment,
			"sales_order": doc.sales_order,
			"purchase_order": doc.name,
			"supplier": doc.supplier,
			"leg": "Supplier to Customer" if drop_ship else "Supplier to Warehouse",
			"status": "Dispatched",
			"carrier": carrier[:140],
			"tracking_number": tracking_number[:140],
			"tracking_url": (tracking_url or "").strip()[:500] or None,
			"dispatched_on": now_datetime(),
			"idempotency_key": key,
			"tracking_events": [{"event_time": now_datetime(), "status": "Dispatched", "source": "Supplier"}],
		}
	)
	try:
		shipment.insert(ignore_permissions=True)
	except frappe.UniqueValidationError:
		frappe.db.rollback()
		return {
			"shipment": frappe.db.get_value("Shipment", {"idempotency_key": key}, "name"),
			"created": False,
		}

	if doc.status == "Dispatched" and doc.fulfilment:
		frappe.db.set_value("Fulfilment", doc.fulfilment, "status", "Dispatched by Supplier")
	if drop_ship:
		for ln in lines:
			item = rows[str(ln.get("item"))].sales_order_item
			if item and cint(rows[str(ln.get("item"))].dispatched_qty) >= cint(
				rows[str(ln.get("item"))].confirmed_qty
			):
				frappe.db.set_value("Sales Order Item", item, "item_status", "Dispatched")
	audit.log("Create", "Shipment", shipment.name, remarks=f"Supplier dispatch for {po}")
	if drop_ship:
		_recompute(doc.sales_order)
	return {"shipment": shipment.name, "created": True, "status": doc.status}


def cancel_for_order(order: str, reason: str | None = None):
	"""Order cancelled: cancel its open supplier POs/fulfilments and tell the suppliers."""
	for po in frappe.get_all(
		"Purchase Order",
		filters={"sales_order": order, "docstatus": 1, "status": ("in", OPEN_PO)},
		pluck="name",
	):
		frappe.db.set_value("Purchase Order", po, "status", "Cancelled", update_modified=True)
		notify_supplier(po, "cancelled", reason)
	for ful in frappe.get_all(
		"Fulfilment",
		filters={
			"sales_order": order,
			"source_type": "Supplier",
			"status": ("in", ("Pending", "PO Created", "Confirmed")),
		},
		pluck="name",
	):
		frappe.db.set_value("Fulfilment", ful, "status", "Cancelled")


# ---------------------------------------------------------------- availability


SUPPLIER_EDITABLE = (
	"availability_status",
	"available_qty",
	"cost_price",
	"lead_time_days",
	"min_order_qty",
	"supplier_sku",
)
STATUSES = ("In Stock", "Limited", "Out of Stock", "Discontinued")
MAX_ROWS = 500


def update_availability(supplier: str, rows: list[dict]) -> dict:
	"""Bulk update of a supplier's own listings. Rows match by `id`, `product_variant` or `supplier_sku`."""
	if len(rows) > MAX_ROWS:
		frappe.throw(_("Send at most {0} rows at a time").format(MAX_ROWS))
	updated, errors = 0, []
	for i, row in enumerate(rows, start=1):
		try:
			name = _match_listing(supplier, row)
			doc = frappe.get_doc("Supplier Product", name)
			if "availability_status" in row and row["availability_status"] not in STATUSES:
				raise frappe.ValidationError(
					_("Unknown availability status {0}").format(row["availability_status"])
				)
			for field in SUPPLIER_EDITABLE:
				if field in row and row[field] not in (None, ""):
					doc.set(
						field,
						flt(row[field])
						if field == "cost_price"
						else cint(row[field])
						if field in ("available_qty", "lead_time_days", "min_order_qty")
						else row[field],
					)
			doc.flags.via_purchasing = True
			doc.save(ignore_permissions=True)
			updated += 1
		except frappe.ValidationError as e:
			frappe.clear_messages()
			errors.append({"row": i, "error": str(e)})
	return {"updated": updated, "errors": errors}


def _match_listing(supplier: str, row: dict) -> str:
	filters = {"supplier": supplier}
	if row.get("id"):
		filters["name"] = row["id"]
	elif row.get("product_variant"):
		filters["product_variant"] = row["product_variant"]
	elif row.get("supplier_sku"):
		filters["supplier_sku"] = row["supplier_sku"]
	else:
		raise frappe.ValidationError(_("Give id, product_variant or supplier_sku"))
	names = frappe.get_all("Supplier Product", filters=filters, pluck="name", limit=2)
	if len(names) != 1:
		raise frappe.ValidationError(_("No unique listing matches this row"))
	return names[0]


# ---------------------------------------------------------------- notifications


def notify_supplier(po: str, event: str, reason: str | None = None):
	"""Email the supplier (queued with the transaction, so a rollback drops it)."""
	doc = frappe.get_doc("Purchase Order", po)
	email = frappe.db.get_value("Supplier", doc.supplier, "email")
	if not email:
		return
	seller = _settings().seller_legal_name or "Lens Commerce"
	subject = {
		"new": _("New purchase order {0} from {1}"),
		"cancelled": _("Purchase order {0} from {1} is cancelled"),
	}[event].format(po, seller)
	_send(
		recipients=[email],
		subject=subject,
		template="purchase_order",
		args={"po": po_view(doc), "event": event, "reason": reason, "seller": seller},
		reference_doctype="Purchase Order",
		reference_name=po,
		now=False,
	)


def _send(**kwargs):
	"""Mail problems (e.g. no outgoing account) must not block purchasing; they are logged for ops."""
	try:
		frappe.sendmail(**kwargs)
	except frappe.OutgoingEmailError:
		frappe.clear_last_message()
		frappe.log_error(title="Lens Commerce: supplier email not sent", message=kwargs.get("subject"))


def send_sla_alerts():
	"""Hourly: POs still unconfirmed SLA_HOURS after sending → email Purchase Managers (once per PO)."""
	now = now_datetime()
	window = (
		frappe.utils.add_to_date(now, hours=-(SLA_HOURS + 1)),
		frappe.utils.add_to_date(now, hours=-SLA_HOURS),
	)
	late = frappe.get_all(
		"Purchase Order",
		filters={"docstatus": 1, "status": "Sent", "creation": ("between", window)},
		fields=["name", "supplier"],
	)
	if not late:
		return
	managers = frappe.get_all(
		"Has Role",
		filters={"role": "Purchase Manager", "parenttype": "User"},
		pluck="parent",
	)
	recipients = [u for u in set(managers) if frappe.db.get_value("User", u, "enabled")]
	if recipients:
		_send(
			recipients=recipients,
			subject=_("{0} purchase orders not confirmed within {1} hours").format(len(late), SLA_HOURS),
			message="<br>".join(f"{p.name} ({p.supplier})" for p in late),
		)


# ---------------------------------------------------------------- read model


def po_view(doc) -> dict:
	"""What a supplier may see: no customer email, Rx or order value (docs/06 §6.4)."""
	from lens_commerce.services import cart as cart_service

	details = cart_service._variant_details([r.product_variant for r in doc.items])
	drop_ship = doc.po_type == "Drop Ship"
	ship_to = (
		{"type": "Customer", "address": doc.ship_to_address_snapshot}
		if drop_ship
		else {
			"type": "Warehouse",
			"warehouse": doc.ship_to_warehouse,
			"address": frappe.db.get_value("Warehouse", doc.ship_to_warehouse, "address"),
		}
	)
	items = []
	for r in doc.items:
		d = details.get(r.product_variant) or frappe._dict()
		items.append(
			{
				"id": r.name,
				"product": d.product_name,
				"sku": d.sku,
				"supplier_sku": r.supplier_sku,
				"params": cart_service.lens_params(d) if d.product_type == "Contact Lens" else {},
				"qty": cint(r.qty),
				"confirmed_qty": cint(r.confirmed_qty),
				"dispatched_qty": cint(r.dispatched_qty),
				"unit_cost": flt(r.unit_cost),
				"amount": flt(r.amount),
				"batch_no": r.batch_no,
				"expiry_date": r.expiry_date,
			}
		)
	shipments = frappe.get_all(
		"Shipment",
		filters={"purchase_order": doc.name},
		fields=["name", "carrier", "tracking_number", "status", "dispatched_on"],
		order_by="creation asc",
	)
	return {
		"id": doc.name,
		"status": doc.status,
		"po_type": doc.po_type,
		"order_date": doc.order_date,
		"ship_to": ship_to,
		"supplier_reference": doc.supplier_reference,
		"expected_dispatch_date": doc.expected_dispatch_date,
		"confirmed_on": doc.confirmed_on,
		"rejection_reason": doc.rejection_reason,
		"total_cost": flt(doc.total_cost),
		"items": items,
		"shipments": shipments,
	}
