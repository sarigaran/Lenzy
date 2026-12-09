"""Validation shared by Cart Item and Sales Order Item rows."""

import frappe
from frappe import _
from frappe.utils import cint


def validate_line_items(rows, customer: str, max_qty: int = 20):
	for row in rows:
		qty = cint(row.qty)
		if not 1 <= qty <= max_qty:
			frappe.throw(_("Row {0}: quantity must be between 1 and {1}").format(row.idx, max_qty))
		variant = frappe.get_cached_value(
			"Product Variant", row.product_variant, ["product", "is_active"], as_dict=True
		)
		if not variant or variant.product != row.product:
			frappe.throw(_("Row {0}: variant does not belong to the product").format(row.idx))
		if not variant.is_active:
			frappe.throw(
				_("Row {0}: variant {1} is no longer available").format(row.idx, row.product_variant)
			)
		product_type = frappe.get_cached_value("Product", row.product, "product_type")
		if product_type == "Contact Lens":
			if row.eye not in ("Right", "Left", "Both"):
				frappe.throw(_("Row {0}: choose which eye this lens is for").format(row.idx))
		else:
			row.eye = "N/A"
		if row.prescription and frappe.db.get_value("Prescription", row.prescription, "customer") != customer:
			frappe.throw(_("Row {0}: prescription belongs to another customer").format(row.idx))
	_validate_eye_pairs(rows)


def _validate_eye_pairs(rows):
	"""Within a line_group, each eye appears at most once."""
	seen = set()
	for row in rows:
		if not row.line_group or row.eye == "N/A":
			continue
		key = (row.line_group, row.eye)
		if key in seen:
			frappe.throw(_("Row {0}: {1} eye appears twice in the same lens pair").format(row.idx, row.eye))
		seen.add(key)
