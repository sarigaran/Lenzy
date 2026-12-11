"""Record-level permission hooks (wired in hooks.py).

Customers have no DocType permissions at all: every customer read/write goes through
lens_commerce.api.v1, which resolves the customer from the session and filters by it.

Supplier portal users are scoped to the supplier(s) whose `portal_users` table lists them.
Users holding any staff role are not restricted here (DocType perms still apply).
"""

import frappe

STAFF_ROLES = frozenset(
	{
		"System Manager",
		"Lens Admin",
		"Catalog Manager",
		"Order Manager",
		"Purchase Manager",
		"Inventory Manager",
		"Optometrist",
		"Support Agent",
		"Finance",
		"Auditor",
	}
)

DESK_ROLES = STAFF_ROLES | {"Supplier User"}


def check_app_permission() -> bool:
	"""Show the Lens Commerce tile on the desk apps screen to staff and supplier users."""
	if frappe.session.user == "Administrator":
		return True
	return bool(DESK_ROLES.intersection(frappe.get_roles()))


# doctype -> field holding the supplier
SUPPLIER_SCOPED = {
	"Supplier": "name",
	"Supplier Product": "supplier",
	"Purchase Order": "supplier",
	"Fulfilment": "supplier",
	"Shipment": "supplier",
}


def get_user_suppliers(user: str | None = None) -> list[str]:
	user = user or frappe.session.user
	return frappe.get_all(
		"Supplier Portal User",
		filters={"user": user, "parenttype": "Supplier", "parentfield": "portal_users"},
		pluck="parent",
	)


def is_supplier_only_user(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return False
	roles = set(frappe.get_roles(user))
	return "Supplier User" in roles and not (roles & STAFF_ROLES)


def _supplier_condition(doctype: str, user: str | None) -> str:
	if not is_supplier_only_user(user):
		return ""
	suppliers = get_user_suppliers(user)
	if not suppliers:
		return "1=0"
	values = ", ".join(frappe.db.escape(s) for s in suppliers)
	return f"`tab{doctype}`.`{SUPPLIER_SCOPED[doctype]}` in ({values})"


def _supplier_has_permission(doc, user: str | None) -> bool | None:
	if not is_supplier_only_user(user):
		return None  # defer to standard checks
	return doc.get(SUPPLIER_SCOPED[doc.doctype]) in get_user_suppliers(user)


# ---- permission_query_conditions (signature: user, doctype=None)
def supplier_query(user=None, doctype=None):
	return _supplier_condition(doctype, user)


def supplier_doc_query(user=None, doctype=None):
	return _supplier_condition("Supplier", user)


def supplier_product_query(user=None, doctype=None):
	return _supplier_condition("Supplier Product", user)


def purchase_order_query(user=None, doctype=None):
	return _supplier_condition("Purchase Order", user)


def fulfilment_query(user=None, doctype=None):
	return _supplier_condition("Fulfilment", user)


def shipment_query(user=None, doctype=None):
	return _supplier_condition("Shipment", user)


# ---- has_permission (signature: doc, ptype, user)
def supplier_has_permission(doc, ptype=None, user=None, debug=False):
	# Frappe treats any falsy return (including None) as a denial; True means "no objection".
	return _supplier_has_permission(doc, user) is not False


# ---- Optometrists see only orders that need a prescription (docs/07 "R (Rx-linked)")
ORDER_ROLES = frozenset(
	{
		"System Manager",
		"Lens Admin",
		"Order Manager",
		"Support Agent",
		"Finance",
		"Inventory Manager",
		"Purchase Manager",
		"Auditor",
	}
)


def _optometrist_only(user: str | None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator":
		return False
	roles = set(frappe.get_roles(user))
	return "Optometrist" in roles and not (roles & ORDER_ROLES)


def sales_order_query(user=None, doctype=None):
	if _optometrist_only(user):
		return "`tabSales Order`.`prescription_required` = 1"
	return ""


def sales_order_has_permission(doc, ptype=None, user=None, debug=False):
	if _optometrist_only(user):
		return bool(doc.get("prescription_required"))
	return True
