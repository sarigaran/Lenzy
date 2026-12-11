import frappe
from frappe.rate_limiter import rate_limit

from lens_commerce.api.utils import api_response, require_customer
from lens_commerce.services import checkout, orders


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=30, seconds=60)
def check_pincode(pincode: str):
	return api_response(checkout.check_pincode(pincode))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def get_summary(
	shipping_address: str | None = None,
	payment_method: str | None = None,
	prescription: str | None = None,
):
	customer = require_customer()
	return api_response(checkout.get_summary(customer, shipping_address, payment_method, prescription))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=5, seconds=60)
def place_order(
	shipping_address: str,
	payment_method: str,
	idempotency_key: str,
	billing_address: str | None = None,
	prescription: str | None = None,
	customer_notes: str | None = None,
):
	customer = require_customer()
	order, created = checkout.place_order(
		customer,
		shipping_address=shipping_address,
		payment_method=payment_method,
		idempotency_key=idempotency_key,
		billing_address=billing_address or None,
		prescription=prescription or None,
		customer_notes=customer_notes,
	)
	return api_response(orders.serialize_order(order, customer), meta={"created": created})
