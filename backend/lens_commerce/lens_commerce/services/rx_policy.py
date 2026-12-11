"""Which orders need a verified prescription (Lens Commerce Settings.rx_required_mode).

- All Lens Orders: every contact lens line (solutions/accessories never).
- Toric & Multifocal Only: toric and multifocal lenses only.
- Optional: never required (customers may still attach one).
"""

import frappe
from frappe.utils import getdate, today


def product_requires_rx(product: str) -> bool:
	p = frappe.get_cached_value("Product", product, ["product_type", "lens_type"], as_dict=True)
	if not p or p.product_type != "Contact Lens":
		return False
	mode = frappe.get_cached_doc("Lens Commerce Settings").rx_required_mode
	if mode == "All Lens Orders":
		return True
	if mode == "Toric & Multifocal Only":
		return p.lens_type in ("Toric", "Multifocal")
	return False


def is_usable(prescription: str | None, customer: str) -> bool:
	"""Approved, active, unexpired and owned by `customer`."""
	if not prescription:
		return False
	rx = frappe.db.get_value(
		"Prescription", prescription, ["customer", "status", "is_active", "expiry_date"], as_dict=True
	)
	return bool(
		rx
		and rx.customer == customer
		and rx.status == "Approved"
		and rx.is_active
		and rx.expiry_date
		and getdate(rx.expiry_date) >= getdate(today())
	)


def check_attachable(prescription: str, customer: str) -> None:
	"""A customer may attach their own prescription unless it was rejected or has expired."""
	rx = frappe.db.get_value("Prescription", prescription, ["customer", "status"], as_dict=True)
	if not rx or rx.customer != customer:
		frappe.throw(frappe._("Prescription not found"), frappe.DoesNotExistError)
	if rx.status in ("Rejected", "Expired"):
		frappe.throw(frappe._("This prescription is {0}. Please upload a new one.").format(rx.status.lower()))


def list_usable(customer: str) -> list[dict]:
	"""Prescriptions the customer can pick at checkout (approved and valid, or awaiting review)."""
	return frappe.get_all(
		"Prescription",
		filters={
			"customer": customer,
			"is_active": 1,
			"status": ("in", ("Approved", "Submitted", "Under Review")),
		},
		fields=["name", "patient_name", "prescription_date", "expiry_date", "status"],
		order_by="prescription_date desc",
	)
