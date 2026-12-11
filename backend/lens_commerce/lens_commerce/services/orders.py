"""Customer-safe order read models (no internal notes, supplier, cost or fulfilment internals)."""

import frappe
from frappe import _
from frappe.utils import cint

from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import cart as cart_service
from lens_commerce.services import fulfilment, returns
from lens_commerce.services import order_state_machine as osm

# customers may cancel until the warehouse has packed or anything has shipped (staff can go further)
CUSTOMER_CANCELLABLE = osm.CANCELLABLE
PACKED_OR_LATER = ("Packed", "Shipped", "Delivered")


def customer_can_cancel(so) -> bool:
	if so.docstatus != 1 or so.status not in CUSTOMER_CANCELLABLE:
		return False
	if frappe.db.exists("Fulfilment", {"sales_order": so.name, "status": ("in", PACKED_OR_LATER)}):
		return False
	return not fulfilment.has_customer_shipment(so.name)


def _get_own(order: str, customer: str):
	if not order or frappe.db.get_value("Sales Order", order, "customer") != customer:
		frappe.throw(_("Order not found"), frappe.DoesNotExistError)
	return frappe.get_doc("Sales Order", order)


def serialize_order(order: str, customer: str) -> dict:
	so = _get_own(order, customer)
	details = cart_service._variant_details([r.product_variant for r in so.items])
	items = []
	for r in so.items:
		d = details.get(r.product_variant) or frappe._dict()
		items.append(
			{
				"id": r.name,
				"line_group": r.line_group,
				"eye": r.eye,
				"product": {"slug": d.slug, "name": d.product_name, "image": d.image},
				"sku": r.sku,
				"params": cart_service.lens_params(d) if d.product_type == "Contact Lens" else {},
				"qty": cint(r.qty),
				"mrp": r.mrp,
				"unit_price": r.unit_price,
				"discount_amount": r.discount_amount,
				"gst_rate": r.gst_rate,
				"taxable_value": r.taxable_value,
				"tax_amount": r.tax_amount,
				"amount": r.amount,
				"status": r.item_status,
				"returned_qty": cint(r.returned_qty),
			}
		)
	history = [
		{"status": h.to_status, "at": h.changed_on}
		for h in frappe.get_all(
			"Order Status History",
			filters={"sales_order": so.name},
			fields=["to_status", "changed_on"],
			order_by="changed_on asc, creation asc",
		)
	]
	return {
		"id": so.name,
		"order_date": so.order_date,
		"status": so.status,
		"payment_status": so.payment_status,
		"payment_method": so.payment_method,
		"prescription_required": bool(so.prescription_required),
		"prescription": _rx_summary(so),
		"shipping_address": so.shipping_address_snapshot,
		"billing_address": so.billing_address_snapshot,
		"place_of_supply_state": so.place_of_supply_state,
		"coupon": so.coupon,
		"customer_notes": so.customer_notes,
		"can_cancel": customer_can_cancel(so),
		"items": items,
		"totals": {
			"subtotal": so.subtotal,
			"discount_amount": so.discount_amount,
			"shipping_charge": so.shipping_charge,
			"cod_charge": so.cod_charge,
			"taxable_amount": so.taxable_amount,
			"cgst": so.cgst_amount,
			"sgst": so.sgst_amount,
			"igst": so.igst_amount,
			"grand_total": so.grand_total,
		},
		"history": history,
		"shipments": fulfilment.customer_shipments(so.name) if so.docstatus == 1 else [],
		"can_return": returns.can_return(so),
		"return_window_until": returns.window_until(so),
		"returnable": returns.returnable_qty(so.name) if so.status in returns.RETURNABLE_ORDER else {},
		"returns": returns.customer_view(so.name),
	}


def cancel_order(customer: str, order: str, reason: str | None = None):
	so = _get_own(order, customer)
	if not customer_can_cancel(so):
		frappe.throw(
			_("This order can no longer be cancelled online. Please contact support."),
			InvalidTransitionError,
		)
	reason = (reason or "").strip()[:500]
	osm.transition(
		order, "Cancelled", source="Customer", reason=f"Cancelled by customer: {reason or 'no reason given'}"
	)


def _rx_summary(so) -> dict | None:
	"""Customer-visible state of the order's prescription (no clinical values)."""
	if not so.prescription:
		return None
	rx = frappe.db.get_value(
		"Prescription", so.prescription, ["name", "patient_name", "status", "rejection_reason"], as_dict=True
	)
	if not rx:
		return None
	review = frappe.get_all(
		"Prescription Verification",
		filters={"prescription": rx.name, "sales_order": so.name},
		fields=["status", "notes"],
		order_by="creation desc",
		limit=1,
	)
	review = review[0] if review else None
	return {
		"id": rx.name,
		"patient_name": rx.patient_name,
		"status": rx.status,
		"review_status": review.status if review else None,
		# optometrist notes are shown only when the customer has to act on them
		"review_note": review.notes if review and review.status in ("Needs Info", "Rejected") else None,
	}


def list_orders(customer: str, page_size: int, offset: int) -> tuple[list[dict], int]:
	filters = {"customer": customer, "docstatus": ("!=", 0)}
	rows = frappe.get_all(
		"Sales Order",
		filters=filters,
		fields=["name", "order_date", "status", "payment_status", "grand_total"],
		order_by="order_date desc",
		limit_start=offset,
		limit_page_length=page_size,
		ignore_permissions=True,
	)
	for r in rows:
		r["id"] = r.pop("name")
	if rows:
		counts = dict(
			frappe.db.sql(
				"""select parent, sum(qty) from `tabSales Order Item`
				where parenttype = 'Sales Order' and parent in %s group by parent""",
				(tuple(r.id for r in rows),),
			)
		)
		for r in rows:
			r["item_count"] = cint(counts.get(r.id))
	return rows, frappe.db.count("Sales Order", filters)
