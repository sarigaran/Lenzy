"""Customer account: saved addresses. Customer id always comes from the session."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from lens_commerce.api.utils import api_response, require_customer

MAX_ADDRESSES = 20
EDITABLE = (
	"label",
	"address_type",
	"full_name",
	"phone",
	"address_line1",
	"address_line2",
	"landmark",
	"city",
	"state",
	"pincode",
	"gstin",
)
FIELDS = ["name", "is_default", *EDITABLE]


def _serialize(row) -> dict:
	out = {f: row.get(f) for f in EDITABLE}
	out["id"] = row.get("name")
	out["is_default"] = bool(row.get("is_default"))
	return out


def _own(customer: str, address: str):
	doc = frappe.get_doc("Customer Address", address) if address else None
	if not doc or doc.customer != customer or doc.is_deleted:
		frappe.throw(_("Address not found"), frappe.DoesNotExistError)
	return doc


def _set_profile_defaults(customer: str, address: str):
	profile = frappe.get_doc("Customer Profile", customer)
	profile.default_shipping_address = address
	profile.default_billing_address = address
	profile.flags.ignore_permissions = True
	profile.save()


def _clear_profile_defaults(customer: str, address: str):
	for field in ("default_shipping_address", "default_billing_address"):
		if frappe.db.get_value("Customer Profile", customer, field) == address:
			frappe.db.set_value("Customer Profile", customer, field, None)


@frappe.whitelist(methods=["GET"])
def list_addresses():
	customer = require_customer()
	rows = frappe.get_all(
		"Customer Address",
		filters={"customer": customer, "is_deleted": 0},
		fields=FIELDS,
		order_by="is_default desc, modified desc",
		ignore_permissions=True,
	)
	return api_response([_serialize(r) for r in rows])


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=20, seconds=60 * 60)
def add_address(**kwargs):
	customer = require_customer()
	if frappe.db.count("Customer Address", {"customer": customer, "is_deleted": 0}) >= MAX_ADDRESSES:
		frappe.throw(_("You can save up to {0} addresses").format(MAX_ADDRESSES))
	first = not frappe.db.exists("Customer Address", {"customer": customer, "is_deleted": 0})
	doc = frappe.get_doc(
		{
			"doctype": "Customer Address",
			"customer": customer,
			**{f: kwargs.get(f) for f in EDITABLE if kwargs.get(f) is not None},
			"is_default": 1 if first or frappe.utils.cint(kwargs.get("is_default")) else 0,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	if doc.is_default:
		_set_profile_defaults(customer, doc.name)
	return api_response(_serialize(doc))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def update_address(address: str, **kwargs):
	customer = require_customer()
	doc = _own(customer, address)
	for f in EDITABLE:
		if f in kwargs:
			doc.set(f, kwargs[f])
	doc.flags.ignore_permissions = True
	doc.save()
	return api_response(_serialize(doc))


@frappe.whitelist(methods=["POST"])
def delete_address(address: str):
	"""Soft delete: orders keep referencing the address and its snapshot."""
	customer = require_customer()
	doc = _own(customer, address)
	was_default = doc.is_default
	doc.is_deleted = 1
	doc.flags.ignore_permissions = True
	doc.save()
	_clear_profile_defaults(customer, address)
	if was_default:
		nxt = frappe.db.get_value(
			"Customer Address", {"customer": customer, "is_deleted": 0}, "name", order_by="modified desc"
		)
		if nxt:
			frappe.db.set_value("Customer Address", nxt, "is_default", 1)
			_set_profile_defaults(customer, nxt)
	return api_response({"id": address, "deleted": True})


@frappe.whitelist(methods=["POST"])
def set_default_address(address: str):
	customer = require_customer()
	doc = _own(customer, address)
	doc.is_default = 1
	doc.flags.ignore_permissions = True
	doc.save()
	_set_profile_defaults(customer, doc.name)
	return api_response(_serialize(doc))
