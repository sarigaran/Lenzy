"""Supplier actions (Desk supplier workspace). Supplier users act on their own supplier's records only;
purchasing staff may act on behalf of any supplier. Not reachable through the storefront BFF."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit

from lens_commerce.api.utils import api_response, page_meta, paginate
from lens_commerce.permissions import get_user_suppliers, is_supplier_only_user
from lens_commerce.services import fulfilment, purchasing

STAFF_ROLES = ("Purchase Manager", "Lens Admin", "System Manager")
PO_STATUSES = (
	"Sent",
	"Confirmed",
	"Partially Confirmed",
	"Rejected",
	"Dispatched",
	"Partially Received",
	"Received",
	"Closed",
	"Cancelled",
)


def _parse(value):
	if isinstance(value, str) and value.strip():
		return frappe.parse_json(value)
	return value


def _scope() -> list[str] | None:
	"""Supplier names the user may act for; None means any (purchasing staff)."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Please log in"), frappe.AuthenticationError)
	if is_supplier_only_user():
		suppliers = get_user_suppliers()
		if not suppliers:
			frappe.throw(_("Your account is not linked to a supplier"), frappe.PermissionError)
		return suppliers
	if set(STAFF_ROLES) & set(frappe.get_roles()):
		return None
	frappe.throw(_("Not permitted"), frappe.PermissionError)


def _own_po(po: str) -> str:
	scope = _scope()
	supplier = frappe.db.get_value("Purchase Order", {"name": po, "docstatus": 1}, "supplier")
	if not supplier or (scope is not None and supplier not in scope):
		frappe.throw(_("Purchase order not found"), frappe.DoesNotExistError)
	return po


def _own_supplier(supplier: str | None) -> str:
	scope = _scope()
	if scope is None:
		if not supplier or not frappe.db.exists("Supplier", supplier):
			frappe.throw(_("Choose a supplier"))
		return supplier
	if supplier and supplier not in scope:
		frappe.throw(_("Supplier not found"), frappe.DoesNotExistError)
	return supplier or scope[0]


@frappe.whitelist(methods=["GET"])
def list_purchase_orders(status: str | None = None, page: int | None = None, page_size: int | None = None):
	scope = _scope()
	page, page_size, offset = paginate(page, page_size)
	filters = {"docstatus": 1}
	if scope is not None:
		filters["supplier"] = ("in", scope)
	if status:
		if status not in PO_STATUSES:
			frappe.throw(_("Unknown status {0}").format(status))
		filters["status"] = status
	rows = frappe.get_all(
		"Purchase Order",
		filters=filters,
		fields=[
			"name",
			"supplier",
			"status",
			"po_type",
			"order_date",
			"expected_dispatch_date",
			"total_cost",
		],
		order_by="creation desc",
		limit_start=offset,
		limit_page_length=page_size,
		ignore_permissions=True,
	)
	for r in rows:
		r["id"] = r.pop("name")
	return api_response(rows, page_meta(page, page_size, frappe.db.count("Purchase Order", filters)))


@frappe.whitelist(methods=["GET"])
def get_purchase_order(po: str):
	_own_po(po)
	return api_response(purchasing.po_view(frappe.get_doc("Purchase Order", po)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def confirm_purchase_order(
	po: str,
	lines: list | str | None = None,
	supplier_reference: str | None = None,
	expected_dispatch_date: str | None = None,
):
	_own_po(po)
	return api_response(
		purchasing.confirm(po, _parse(lines), supplier_reference, expected_dispatch_date or None)
	)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def reject_purchase_order(po: str, reason: str):
	_own_po(po)
	return api_response(purchasing.reject(po, reason))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=60, seconds=60)
def add_dispatch(
	po: str,
	carrier: str,
	tracking_number: str,
	lines: list | str,
	idempotency_key: str,
	tracking_url: str | None = None,
):
	_own_po(po)
	return api_response(
		purchasing.add_dispatch(
			po, carrier, tracking_number, _parse(lines) or [], idempotency_key, tracking_url
		)
	)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def update_availability(rows: list | str, supplier: str | None = None):
	supplier = _own_supplier(supplier)
	return api_response(purchasing.update_availability(supplier, _parse(rows) or []))


SUPPLIER_SHIPMENT_STATUSES = ("In Transit", "Out for Delivery", "Delivered", "Delivery Failed")


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=120, seconds=60)
def update_shipment(
	shipment: str,
	status: str,
	location: str | None = None,
	remarks: str | None = None,
	event_time: str | None = None,
):
	"""Tracking updates on a supplier's own direct (drop-ship) shipments."""
	scope = _scope()
	ship = frappe.db.get_value("Shipment", shipment, ["supplier", "leg"], as_dict=True)
	if not ship or (scope is not None and ship.supplier not in scope) or ship.leg != "Supplier to Customer":
		frappe.throw(_("Shipment not found"), frappe.DoesNotExistError)
	return api_response(
		fulfilment.update_shipment(
			shipment,
			status,
			location,
			remarks,
			event_time or None,
			source="Supplier",
			allowed=SUPPLIER_SHIPMENT_STATUSES,
		)
	)
