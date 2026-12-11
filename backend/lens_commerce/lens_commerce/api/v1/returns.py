"""Customer returns. The customer is always the session's; orders are checked for ownership."""

import frappe
from frappe.rate_limiter import rate_limit

from lens_commerce.api.utils import api_response, require_customer
from lens_commerce.services import orders, returns


def _parse(value):
	return frappe.parse_json(value) if isinstance(value, str) and value.strip() else value


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def create(
	order: str,
	items: list | str,
	reason_category: str,
	description: str | None = None,
	resolution: str | None = None,
):
	"""items: [{item: order line id, qty, condition?}]"""
	customer = require_customer()
	returns.create(customer, order, _parse(items) or [], reason_category, description, resolution or "Refund")
	return api_response(orders.serialize_order(order, customer))


@frappe.whitelist(methods=["GET"])
def reasons():
	return api_response({"reasons": list(returns.REASONS), "conditions": list(returns.CONDITIONS)})
