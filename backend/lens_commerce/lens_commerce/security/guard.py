"""Request-level guards (registered in hooks.before_request)."""

import frappe
from frappe import _

# Methods a logged-in Website User (customer) may call. Everything a customer
# needs is exposed under lens_commerce.api.v1; Frappe core endpoints such as
# frappe.client.* are blocked as defence in depth on top of DocType permissions.
WEBSITE_USER_METHOD_PREFIXES = ("lens_commerce.api.v1.",)
WEBSITE_USER_METHOD_EXACT = frozenset({"login", "logout", "ping", "frappe.auth.get_logged_user"})

_METHOD_PATH_PREFIXES = ("/api/method/", "/api/v1/method/", "/api/v2/method/")
_BLOCKED_PATH_PREFIXES = (
	"/api/resource",
	"/api/v1/resource",
	"/api/v2/document",
	"/api/v2/doctype",
	"/api/v2/discovery",
	"/api/v2/mcp",
)


def restrict_website_user_api():
	request = getattr(frappe.local, "request", None)
	if not request:
		return

	path = request.path or ""
	if not path.startswith("/api/"):
		return

	user = frappe.session.user
	if user in ("Guest", "Administrator"):
		# Guest access is governed by allow_guest on whitelisted methods.
		return

	if frappe.get_cached_value("User", user, "user_type") != "Website User":
		return

	if path.startswith(_BLOCKED_PATH_PREFIXES):
		_deny()

	for prefix in _METHOD_PATH_PREFIXES:
		if path.startswith(prefix):
			method = path[len(prefix) :].strip("/")
			if method in WEBSITE_USER_METHOD_EXACT or method.startswith(WEBSITE_USER_METHOD_PREFIXES):
				return
			_deny()


def _deny():
	frappe.throw(_("Not permitted"), frappe.PermissionError)
