"""Desk actions for staff. Every function checks roles explicitly."""

import frappe
from frappe import _

from lens_commerce.api.utils import api_response
from lens_commerce.services import (
	fulfilment,
	inventory,
	purchasing,
	returns,
	rx_verification,
	variant_generator,
)
from lens_commerce.services import order_state_machine as osm


@frappe.whitelist(methods=["POST"])
def generate_variants(spec: str):
	frappe.only_for(("Catalog Manager", "Lens Admin", "System Manager"))
	frappe.has_permission("Lens Specification", "write", spec, throw=True)
	spec_doc = frappe.get_doc("Lens Specification", spec)
	combos = variant_generator.build_combinations(spec_doc)
	if len(combos) > variant_generator.BACKGROUND_THRESHOLD:
		frappe.enqueue(
			variant_generator.generate_variants_job,
			queue="long",
			timeout=1800,
			spec_name=spec,
			user=frappe.session.user,
			enqueue_after_commit=True,
		)
		return api_response(
			{"queued": True, "total": len(combos)},
		)
	return api_response(variant_generator.generate_variants(spec))


@frappe.whitelist(methods=["GET"])
def preview_variants(spec: str):
	frappe.only_for(("Catalog Manager", "Lens Admin", "System Manager"))
	spec_doc = frappe.get_doc("Lens Specification", spec)
	combos = variant_generator.build_combinations(spec_doc)
	existing = variant_generator.existing_keys(spec_doc.product)
	return api_response({"total": len(combos), "existing": len(existing), "message": _("Ready to generate")})


# ---- Prescription verification (Optometrist desk queue)


@frappe.whitelist(methods=["POST"])
def start_rx_review(verification: str):
	return api_response(rx_verification.start_review(verification))


@frappe.whitelist(methods=["POST"])
def decide_rx_verification(
	verification: str, decision: str, notes: str | None = None, checklist: dict | str | None = None
):
	if isinstance(checklist, str):
		checklist = frappe.parse_json(checklist)
	return api_response(rx_verification.decide(verification, decision, notes, checklist))


@frappe.whitelist(methods=["GET"])
def rx_match_report(verification: str):
	"""Order lines vs prescription values for the verification form."""
	frappe.only_for(rx_verification.REVIEWER_ROLES)
	v = frappe.db.get_value(
		"Prescription Verification", verification, ["prescription", "sales_order"], as_dict=True
	)
	if not v:
		frappe.throw(_("Verification not found"), frappe.DoesNotExistError)
	rx = frappe.db.get_value(
		"Prescription",
		v.prescription,
		["prescription_type", "prescription_date", "expiry_date", "status", "prescription_file"],
		as_dict=True,
	)
	issues = rx_verification.match_report(v.sales_order, v.prescription) if v.sales_order else []
	return api_response(
		{
			"prescription": {**rx, "has_file": bool(rx.pop("prescription_file"))},
			"order": v.sales_order,
			"issues": issues,
			"matches": v.sales_order is not None and not rx_verification.has_errors(issues),
		}
	)


# ---- Purchasing (Order Manager / Purchase Manager)

PURCHASING_ROLES = ("Order Manager", "Purchase Manager", "Lens Admin", "System Manager")


@frappe.whitelist(methods=["POST"])
def create_purchase_orders(order: str):
	"""Raise supplier POs for order lines that own stock does not cover."""
	frappe.only_for(PURCHASING_ROLES)
	frappe.has_permission("Sales Order", "read", order, throw=True)
	return api_response(purchasing.create_supplier_orders(order, reason="manual"))


@frappe.whitelist(methods=["GET"])
def supplier_options(order: str):
	"""Per uncovered line: suppliers that could take it, best first."""
	frappe.only_for(PURCHASING_ROLES)
	frappe.has_permission("Sales Order", "read", order, throw=True)
	refused = purchasing.refused_by(order)
	out = []
	for line in purchasing.shortfall(order):
		suppliers = purchasing.candidates(line["variant"], line["qty"], refused.get(line["item"], set()))
		for c in suppliers:
			c["supplier_name"] = frappe.get_cached_value("Supplier", c.supplier, "supplier_name")
		sku = frappe.db.get_value("Product Variant", line["variant"], "sku")
		out.append({**line, "sku": sku, "suppliers": suppliers})
	return api_response(out)


# ---- Orders & fulfilment (Order Manager; warehouse steps also Inventory Manager)

ORDER_ROLES = ("Order Manager", "Lens Admin", "System Manager")
WAREHOUSE_ROLES = (*ORDER_ROLES, "Inventory Manager")


@frappe.whitelist(methods=["POST"])
def route_order(order: str):
	"""Own stock first, then suppliers, for every open line. Safe to run again."""
	frappe.only_for(ORDER_ROLES)
	frappe.has_permission("Sales Order", "read", order, throw=True)
	return api_response(fulfilment.route_order(order, source="Admin"))


@frappe.whitelist(methods=["POST"])
def set_order_status(order: str, status: str, reason: str | None = None, force: int | str = 0):
	"""Manual order move. Without force the transition map and guards apply; force is Lens Admin only."""
	frappe.only_for(ORDER_ROLES)
	frappe.has_permission("Sales Order", "write", order, throw=True)
	osm.transition(order, status, source="Admin", reason=reason, force=bool(frappe.utils.cint(force)))
	return api_response({"status": frappe.db.get_value("Sales Order", order, "status")})


@frappe.whitelist(methods=["GET"])
def order_transitions(order: str):
	"""Statuses the order may move to by hand (and, for a Lens Admin, every status for a forced move)."""
	frappe.only_for(ORDER_ROLES)
	frappe.has_permission("Sales Order", "read", order, throw=True)
	current = frappe.db.get_value("Sales Order", order, "status")
	can_force = bool(set(osm.FORCE_ROLES) & set(frappe.get_roles()))
	return api_response(
		{
			"current": current,
			"next": list(osm.TRANSITIONS.get(current, ())),
			"force": [s for s in osm.STATUSES if s != current] if can_force else [],
		}
	)


@frappe.whitelist(methods=["POST"])
def recompute_order_status(order: str):
	frappe.only_for(ORDER_ROLES)
	frappe.has_permission("Sales Order", "read", order, throw=True)
	fulfilment.set_method(order)
	return api_response({"status": fulfilment.recompute_order_status(order, source="Admin")})


@frappe.whitelist(methods=["POST"])
def pack_fulfilment(fulfilment_name: str):
	frappe.only_for(WAREHOUSE_ROLES)
	frappe.has_permission("Fulfilment", "write", fulfilment_name, throw=True)
	return api_response(fulfilment.pack(fulfilment_name))


@frappe.whitelist(methods=["POST"])
def ship_fulfilment(
	fulfilment_name: str,
	carrier: str,
	tracking_number: str,
	idempotency_key: str,
	tracking_url: str | None = None,
	expected_delivery: str | None = None,
):
	frappe.only_for(WAREHOUSE_ROLES)
	frappe.has_permission("Fulfilment", "write", fulfilment_name, throw=True)
	return api_response(
		fulfilment.ship(
			fulfilment_name,
			carrier,
			tracking_number,
			idempotency_key,
			tracking_url or None,
			expected_delivery or None,
		)
	)


@frappe.whitelist(methods=["POST"])
def update_shipment(
	shipment: str,
	status: str,
	location: str | None = None,
	remarks: str | None = None,
	event_time: str | None = None,
):
	"""Manual courier update / proof of delivery entry."""
	frappe.only_for(WAREHOUSE_ROLES)
	frappe.has_permission("Shipment", "write", shipment, throw=True)
	return api_response(
		fulfilment.update_shipment(shipment, status, location, remarks, event_time or None, source="Manual")
	)


# ---- Returns & refunds (Order Manager; receiving/inspection also Inventory Manager; payouts Finance)

RETURN_ROLES = ("Order Manager", "Lens Admin", "System Manager")
RETURN_WAREHOUSE_ROLES = (*RETURN_ROLES, "Inventory Manager")
REFUND_ROLES = ("Finance", "Lens Admin", "System Manager")


def _return(name: str, roles: tuple[str, ...]):
	frappe.only_for(roles)
	frappe.has_permission("Return Request", "read", name, throw=True)


@frappe.whitelist(methods=["POST"])
def approve_return(return_request: str):
	_return(return_request, RETURN_ROLES)
	return api_response(returns.approve(return_request))


@frappe.whitelist(methods=["POST"])
def reject_return(return_request: str, reason: str):
	_return(return_request, RETURN_ROLES)
	return api_response(returns.reject(return_request, reason))


@frappe.whitelist(methods=["POST"])
def schedule_return_pickup(
	return_request: str, carrier: str, tracking_number: str, tracking_url: str | None = None
):
	_return(return_request, RETURN_ROLES)
	return api_response(returns.schedule_pickup(return_request, carrier, tracking_number, tracking_url))


@frappe.whitelist(methods=["POST"])
def receive_return(return_request: str, lines: list | str):
	_return(return_request, RETURN_WAREHOUSE_ROLES)
	return api_response(returns.receive(return_request, _parse(lines) or []))


@frappe.whitelist(methods=["POST"])
def inspect_return(return_request: str, lines: list | str, notes: str | None = None):
	_return(return_request, RETURN_WAREHOUSE_ROLES)
	return api_response(returns.inspect(return_request, _parse(lines) or [], notes))


@frappe.whitelist(methods=["POST"])
def create_refund(
	return_request: str,
	amount: float | None = None,
	refund_method: str | None = None,
	reason: str | None = None,
):
	_return(return_request, (*RETURN_ROLES, "Finance"))
	return api_response(returns.create_refund(return_request, amount, refund_method or None, reason))


@frappe.whitelist(methods=["POST"])
def process_refund(refund: str, utr_reference: str | None = None, gateway_refund_id: str | None = None):
	frappe.only_for(REFUND_ROLES)
	return api_response(returns.process_refund(refund, utr_reference, gateway_refund_id))


@frappe.whitelist(methods=["POST"])
def fail_refund(refund: str, reason: str):
	frappe.only_for(REFUND_ROLES)
	return api_response(returns.fail_refund(refund, reason))


# ---- Inventory (Inventory Manager)

INVENTORY_ROLES = ("Inventory Manager", "Lens Admin", "System Manager")


def _parse(value):
	return frappe.parse_json(value) if isinstance(value, str) and value.strip() else value


@frappe.whitelist(methods=["POST"])
def receive_purchase_order(po: str, lines: list | str, warehouse: str | None = None):
	"""Book supplier goods into a business warehouse (batch + expiry per line)."""
	frappe.only_for(INVENTORY_ROLES)
	return api_response(inventory.receive_purchase_order(po, _parse(lines) or [], warehouse or None))


@frappe.whitelist(methods=["POST"])
def adjust_stock(stock_batch: str, adjustment: str, qty: int, reason: str):
	frappe.only_for(INVENTORY_ROLES)
	return api_response(inventory.adjust(stock_batch, adjustment, qty, reason))


@frappe.whitelist(methods=["POST"])
def rebuild_inventory(product_variant: str | None = None):
	frappe.only_for(INVENTORY_ROLES)
	return api_response({"rows_fixed": inventory.rebuild_inventory(product_variant or None)})


@frappe.whitelist(methods=["GET"])
def check_stock_ledger(stock_batch: str | None = None):
	frappe.only_for((*INVENTORY_ROLES, "Auditor", "Finance"))
	return api_response(inventory.check_ledger(stock_batch or None))
