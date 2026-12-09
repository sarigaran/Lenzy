"""Shared helpers for lens_commerce.api.v1 endpoints."""

from typing import Any

import frappe
from frappe import _

from lens_commerce.exceptions import NotCustomerError

MAX_PAGE_SIZE = 60
DEFAULT_PAGE_SIZE = 24


def api_response(data: Any = None, meta: dict | None = None) -> dict:
	"""Standard envelope. Frappe wraps it in {"message": ...}."""
	out: dict[str, Any] = {"data": data}
	if meta:
		out["meta"] = meta
	return out


def paginate(page: int | str | None, page_size: int | str | None) -> tuple[int, int, int]:
	"""Return (page, page_size, offset) with clamped values."""
	try:
		page = max(int(page or 1), 1)
	except (TypeError, ValueError):
		page = 1
	try:
		page_size = int(page_size or DEFAULT_PAGE_SIZE)
	except (TypeError, ValueError):
		page_size = DEFAULT_PAGE_SIZE
	page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
	return page, page_size, (page - 1) * page_size


def page_meta(page: int, page_size: int, total: int) -> dict:
	return {"page": page, "page_size": page_size, "total": total}


def require_customer() -> str:
	"""Return the Customer Profile name for the session user, or raise 403.

	Never accept a customer id from the client; always derive it here.
	"""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Please log in"), frappe.AuthenticationError)
	profile = frappe.db.get_value("Customer Profile", {"user": user}, ["name", "is_blocked"], as_dict=True)
	if not profile:
		frappe.throw(_("No customer profile for this account"), NotCustomerError)
	if profile.is_blocked:
		frappe.throw(_("This account is blocked. Please contact support."), NotCustomerError)
	return profile.name
