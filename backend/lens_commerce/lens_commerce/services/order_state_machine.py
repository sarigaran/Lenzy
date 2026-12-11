"""Sales Order status transitions (docs/06-workflows.md §6.5).

All status changes go through `transition()`: it locks the order row, checks the transition map,
writes Order Status History + Audit Log and runs side effects. Phase 6 wires the checkout
transitions (Pending -> Prescription Pending / Processing) and cancellation stock release;
routing, PO and shipment side effects arrive with Phases 8-11.
"""

import frappe
from frappe import _

from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import allocation, audit

CANCELLABLE = (
	"Pending",
	"Prescription Pending",
	"Prescription Under Review",
	"Prescription Approved",
	"Processing",
	"Supplier Assigned",
	"Purchase Order Created",
	"Confirmed",
)

TRANSITIONS: dict[str, tuple[str, ...]] = {
	"Pending": ("Prescription Pending", "Processing", "Cancelled"),
	"Prescription Pending": ("Prescription Under Review", "Cancelled"),
	"Prescription Under Review": ("Prescription Approved", "Prescription Pending", "Cancelled"),
	"Prescription Approved": ("Processing", "Cancelled"),
	"Processing": ("Supplier Assigned", "Cancelled"),
	"Supplier Assigned": ("Purchase Order Created", "Confirmed", "Cancelled"),
	"Purchase Order Created": ("Confirmed", "Supplier Assigned", "Cancelled"),
	"Confirmed": ("Dispatched", "Cancelled"),
	"Dispatched": ("Shipped",),
	"Shipped": ("Delivered",),
	"Delivered": ("Return Requested",),
	"Return Requested": ("Delivered", "Returned"),
	"Returned": ("Refunded",),
	"Cancelled": ("Refunded",),
	"Refunded": (),
}

SOURCES = ("Customer", "Admin", "System", "Supplier", "Scheduler", "Webhook")


def can_transition(from_status: str, to_status: str) -> bool:
	return to_status in TRANSITIONS.get(from_status, ())


def transition(order: str, to_status: str, source: str = "System", reason: str | None = None) -> str:
	if source not in SOURCES:
		frappe.throw(_("Unknown transition source {0}").format(source))
	current = frappe.db.get_value("Sales Order", order, "status", for_update=True)
	if current is None:
		frappe.throw(_("Order {0} not found").format(order), frappe.DoesNotExistError)
	if not can_transition(current, to_status):
		frappe.throw(
			_("Order cannot move from {0} to {1}").format(_(current), _(to_status)), InvalidTransitionError
		)

	_side_effects(order, current, to_status, reason)
	frappe.db.set_value("Sales Order", order, "status", to_status, update_modified=True)
	frappe.get_doc(
		{
			"doctype": "Order Status History",
			"sales_order": order,
			"from_status": current,
			"to_status": to_status,
			"source": source,
			"reason": reason,
		}
	).insert(ignore_permissions=True)
	audit.log(
		"Status Change",
		"Sales Order",
		order,
		changes=[{"field": "status", "from": current, "to": to_status}],
		remarks=reason,
	)
	return to_status


def _side_effects(order: str, current: str, to_status: str, reason: str | None):
	if to_status == "Cancelled":
		allocation.release("Sales Order", order, remarks=reason or "Order cancelled")
		frappe.db.set_value(
			"Sales Order Item",
			{"parent": order, "parenttype": "Sales Order"},
			"item_status",
			"Cancelled",
		)
		if reason:
			frappe.db.set_value("Sales Order", order, "cancellation_reason", reason)
		for payment in frappe.get_all(
			"Payment Record",
			filters={"sales_order": order, "docstatus": 1, "status": ("in", ("Initiated", "Pending"))},
			pluck="name",
		):
			frappe.db.set_value("Payment Record", payment, "status", "Cancelled")
		from lens_commerce.services import rx_verification

		rx_verification.detach_order(order)
		from lens_commerce.services import purchasing

		purchasing.cancel_for_order(order, reason)
		# Captured prepaid payments get a Refund Record in Phase 11 (Cancelled -> Refunded).
