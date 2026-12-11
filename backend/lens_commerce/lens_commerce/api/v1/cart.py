"""Server cart (logged-in customers). Guests keep a local cart that merge_guest_cart imports."""

import frappe
from frappe.rate_limiter import rate_limit

from lens_commerce.api.utils import api_response, require_customer
from lens_commerce.services import cart as cart_service


def _parse(value):
	"""Accept dict/list JSON bodies and JSON strings (query-string clients)."""
	if isinstance(value, str) and value.strip():
		return frappe.parse_json(value)
	return value


@frappe.whitelist(methods=["GET"])
def get():
	customer = require_customer()
	return api_response(cart_service.serialize(cart_service.get_cart(customer)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def add_item(
	slug: str,
	right: dict | None = None,
	left: dict | None = None,
	variant: str | None = None,
	qty: int | None = None,
	prescription: str | None = None,
):
	customer = require_customer()
	cart = cart_service.add_item(
		customer,
		slug,
		right=_parse(right),
		left=_parse(left),
		variant=variant,
		qty=qty,
		prescription=prescription,
	)
	return api_response(cart_service.serialize(cart))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=60)
def update_item(line: str, qty: int):
	customer = require_customer()
	return api_response(cart_service.serialize(cart_service.update_item(customer, line, qty)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=60)
def remove_item(line: str | None = None, line_group: str | None = None):
	customer = require_customer()
	return api_response(cart_service.serialize(cart_service.remove_item(customer, line, line_group)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=10 * 60)
def apply_coupon(code: str):
	customer = require_customer()
	return api_response(cart_service.serialize(cart_service.apply_coupon(customer, code)))


@frappe.whitelist(methods=["POST"])
def remove_coupon():
	customer = require_customer()
	return api_response(cart_service.serialize(cart_service.remove_coupon(customer)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60)
def merge_guest_cart(items: list | None = None):
	customer = require_customer()
	cart, skipped = cart_service.merge_guest_cart(customer, _parse(items) or [])
	return api_response(cart_service.serialize(cart), meta={"skipped": skipped})


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def attach_prescription(prescription: str | None = None, line_group: str | None = None):
	customer = require_customer()
	cart = cart_service.attach_prescription(customer, prescription or None, line_group)
	return api_response(cart_service.serialize(cart))
