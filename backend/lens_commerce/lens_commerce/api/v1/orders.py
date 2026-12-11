import frappe
from frappe.rate_limiter import rate_limit

from lens_commerce.api.utils import api_response, page_meta, paginate, require_customer
from lens_commerce.services import orders, prescriptions


@frappe.whitelist(methods=["GET"])
def list(page: int | None = None, page_size: int | None = None):
	customer = require_customer()
	page, page_size, offset = paginate(page, page_size)
	rows, total = orders.list_orders(customer, page_size, offset)
	return api_response(rows, page_meta(page, page_size, total))


@frappe.whitelist(methods=["GET"])
def get(order: str):
	customer = require_customer()
	return api_response(orders.serialize_order(order, customer))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def attach_prescription(order: str, prescription: str):
	"""Link one of the customer's prescriptions to an order in Prescription Pending."""
	customer = require_customer()
	prescriptions.attach_to_order(customer, order, prescription)
	return api_response(orders.serialize_order(order, customer))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def cancel(order: str, reason: str | None = None):
	"""Customer cancels their own order before it is sent to suppliers / packed."""
	customer = require_customer()
	orders.cancel_order(customer, order, reason)
	return api_response(orders.serialize_order(order, customer))
