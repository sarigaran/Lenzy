"""Customer order notifications (email; SMS arrives with the SMS gateway).

Status changes inside one request are collected and turn into at most one email per order, sent just
before the transaction commits (so a rollback sends nothing). Placing an order that goes straight
through Pending -> Prescription Under Review -> Approved -> Processing sends one "order placed" email.
"""

import frappe
from frappe import _

# final status of a request -> event (when the order did not start at Pending in this request)
EVENTS = {
	"Prescription Pending": "rx_attention",
	"Confirmed": "confirmed",
	"Dispatched": "dispatched",
	"Delivered": "delivered",
	"Cancelled": "cancelled",
	"Return Requested": "return_requested",
	"Returned": "returned",
	"Refunded": "refunded",
}
SUBJECTS = {
	"placed": "Your order {0} is placed",
	"rx_attention": "Order {0}: we need your prescription",
	"rx_approved": "Order {0}: prescription verified",
	"confirmed": "Order {0} is confirmed",
	"dispatched": "Order {0} is on its way",
	"delivered": "Order {0} is delivered",
	"cancelled": "Order {0} is cancelled",
	"return_requested": "Order {0}: we received your return request",
	"return_rejected": "Order {0}: update on your return",
	"returned": "Order {0}: your return is checked",
	"refunded": "Order {0}: your refund is on its way",
}


def _pending() -> dict:
	pending = getattr(frappe.local, "lc_order_events", None)
	if pending is None:
		pending = frappe.local.lc_order_events = {}
	return pending


def order_status_changed(order: str, from_status: str, to_status: str):
	if flush not in frappe.db.before_commit._functions:
		frappe.db.before_commit.add(flush)
		frappe.db.before_rollback.add(reset)
	_pending().setdefault(order, []).append((from_status, to_status))


def reset():
	frappe.local.lc_order_events = {}


def event_for(changes: list[tuple[str, str]]) -> str | None:
	"""One email for all of a request's status changes of an order."""
	if not changes:
		return None
	first_from, final = changes[0][0], changes[-1][1]
	if first_from == "Pending" and final != "Cancelled":
		return "placed"
	if final == "Processing" and first_from.startswith("Prescription"):
		return "rx_approved"
	if final == "Delivered" and any(frm == "Return Requested" for frm, _to in changes):
		return "return_rejected"
	return EVENTS.get(final)


def flush():
	pending, frappe.local.lc_order_events = _pending(), {}
	for order, changes in pending.items():
		event = event_for(changes)
		# a savepoint rollback can undo a change without resetting us: mail only what is still true
		if not event or frappe.db.get_value("Sales Order", order, "status") != changes[-1][1]:
			continue
		try:
			send_order_update(order, event)
		except Exception:
			# a notification must never block the order change it reports
			frappe.log_error(title=f"Lens Commerce: order email for {order} failed")


def send_order_update(order: str, event: str):
	from lens_commerce.services import fulfilment

	so = frappe.db.get_value(
		"Sales Order",
		order,
		["name", "customer", "status", "grand_total", "payment_method", "cancellation_reason"],
		as_dict=True,
	)
	email, name = frappe.db.get_value("Customer Profile", so.customer, ["email", "full_name"])
	if not email:
		return
	settings = frappe.get_cached_doc("Lens Commerce Settings")
	base = (settings.storefront_url or "").rstrip("/")
	_send(
		recipients=[email],
		subject=_(SUBJECTS[event]).format(order),
		template="order_update",
		args={
			"event": event,
			"order": so,
			"customer_name": name,
			"seller": settings.seller_legal_name or "Lens Commerce",
			"order_url": f"{base}/account/orders/{order}" if base else None,
			"shipments": fulfilment.customer_shipments(order) if event == "dispatched" else [],
		},
		reference_doctype="Sales Order",
		reference_name=order,
		now=False,
	)


def _send(**kwargs):
	try:
		frappe.sendmail(**kwargs)
	except frappe.OutgoingEmailError:
		frappe.clear_last_message()
		frappe.log_error(title="Lens Commerce: customer email not sent", message=kwargs.get("subject"))
