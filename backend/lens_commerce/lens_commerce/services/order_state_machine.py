"""Sales Order status transitions (docs/06-workflows.md §6.5).

All status changes go through `transition()`: it locks the order row, checks the transition map
and the guard for the target status, runs side effects, writes Order Status History + Audit Log and
queues the customer notification. Fulfilment-driven statuses (Supplier Assigned .. Delivered) are set
by services/fulfilment.recompute_order_status; staff can still move an order by hand when the guard
holds, and a Lens Admin can force any move with a reason (logged).
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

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
FORCE_ROLES = ("Lens Admin", "System Manager")
STATUSES = tuple(TRANSITIONS)


def can_transition(from_status: str, to_status: str) -> bool:
	return to_status in TRANSITIONS.get(from_status, ())


def transition(
	order: str,
	to_status: str,
	source: str = "System",
	reason: str | None = None,
	force: bool = False,
) -> str:
	if source not in SOURCES:
		frappe.throw(_("Unknown transition source {0}").format(source))
	if to_status not in STATUSES:
		frappe.throw(_("Unknown order status {0}").format(to_status))
	current = frappe.db.get_value("Sales Order", order, "status", for_update=True)
	if current is None:
		frappe.throw(_("Order {0} not found").format(order), frappe.DoesNotExistError)
	if force:
		if not set(FORCE_ROLES) & set(frappe.get_roles()):
			frappe.throw(_("Only a Lens Admin can force an order status"), frappe.PermissionError)
		if len((reason or "").strip()) < 5:
			frappe.throw(_("Give a reason for forcing the order status"))
		if current == to_status:
			frappe.throw(_("Order is already {0}").format(_(current)))
		reason = f"FORCED: {reason.strip()}"
	else:
		if not can_transition(current, to_status):
			frappe.throw(
				_("Order cannot move from {0} to {1}").format(_(current), _(to_status)),
				InvalidTransitionError,
			)
		_guard(order, current, to_status)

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
	from lens_commerce.services import notifications

	notifications.order_status_changed(order, current, to_status)
	return to_status


# statuses that need the order's fulfilments to have got that far
_FULFILMENT_GUARDED = ("Supplier Assigned", "Confirmed", "Dispatched", "Shipped", "Delivered")


def _guard(order: str, current: str, to_status: str):
	from lens_commerce.services import fulfilment

	if to_status == "Cancelled" and fulfilment.has_customer_shipment(order):
		frappe.throw(
			_("Part of this order has already been shipped; it can no longer be cancelled"),
			InvalidTransitionError,
		)
	if to_status in _FULFILMENT_GUARDED and not (
		current == "Purchase Order Created" and to_status == "Supplier Assigned"
	):
		reached = fulfilment.target_status(order)
		if fulfilment.LEVEL[reached] < fulfilment.LEVEL[to_status]:
			frappe.throw(
				_("Order cannot be {0} yet: its fulfilments are at {1}").format(_(to_status), _(reached)),
				InvalidTransitionError,
			)
	if to_status == "Purchase Order Created" and not frappe.db.exists(
		"Purchase Order", {"sales_order": order, "docstatus": 1, "status": ("!=", "Cancelled")}
	):
		frappe.throw(_("No purchase order has been sent for this order"), InvalidTransitionError)


def _side_effects(order: str, current: str, to_status: str, reason: str | None):
	if to_status == "Processing":
		frappe.db.after_commit.add(lambda: _enqueue_routing(order))
	elif to_status == "Delivered" and current != "Return Requested":
		_deliver(order)  # a rejected return goes back to Delivered without delivering again
	elif to_status == "Cancelled":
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
		from lens_commerce.services import fulfilment

		fulfilment.cancel_for_order(order)
		from lens_commerce.services import returns

		returns.refund_cancelled_order(order, reason)  # captured payments get a pending Refund Record


def _enqueue_routing(order: str):
	"""Route in the background once the order is committed; the 10-minute sweep catches misses."""
	try:
		frappe.enqueue(
			"lens_commerce.services.fulfilment.route_order_job",
			order=order,
			job_id=f"lc-route-{order}",
			deduplicate=True,
		)
	except Exception:
		frappe.log_error(title=f"Lens Commerce: could not queue routing for {order}")


def _deliver(order: str):
	"""Everything delivered: remaining reservations sold, COD collected, lines Delivered."""
	allocation.sell("Sales Order", order)
	now = now_datetime()
	frappe.db.set_value("Sales Order", order, "delivered_on", now)
	frappe.db.set_value(
		"Sales Order Item",
		{"parent": order, "parenttype": "Sales Order", "item_status": ("!=", "Cancelled")},
		"item_status",
		"Delivered",
	)
	cod = frappe.get_all(
		"Payment Record",
		filters={"sales_order": order, "docstatus": 1, "payment_method": "COD", "status": "Pending"},
		pluck="name",
	)
	for payment in cod:
		frappe.db.set_value("Payment Record", payment, {"status": "Captured", "paid_on": now})
	if cod:
		frappe.db.set_value("Sales Order", order, "payment_status", "Paid")
