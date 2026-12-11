import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from lens_commerce.utils.common import ensure_unique_combination


class SupplierProduct(Document):
	def validate(self):
		self.validate_supplier_user_edit()
		if (
			self.product_variant
			and frappe.db.get_value("Product Variant", self.product_variant, "product") != self.product
		):
			frappe.throw(
				_("Variant {0} does not belong to product {1}").format(self.product_variant, self.product)
			)
		if flt(self.cost_price) <= 0:
			frappe.throw(_("Cost price must be greater than 0"))
		if (self.min_order_qty or 0) < 1:
			self.min_order_qty = 1
		ensure_unique_combination(self, ["supplier", "product", "product_variant"], "Supplier product")
		if self.availability_status in ("Out of Stock", "Discontinued"):
			self.available_qty = 0
		if self.is_new() or any(
			self.has_value_changed(f) for f in ("availability_status", "available_qty", "cost_price")
		):
			self.last_synced_on = now_datetime()

	def validate_supplier_user_edit(self):
		"""Supplier portal users may maintain availability and cost of their own listings only."""
		from lens_commerce.permissions import is_supplier_only_user
		from lens_commerce.services.purchasing import SUPPLIER_EDITABLE

		if not is_supplier_only_user():
			return
		if self.is_new():
			frappe.throw(_("Ask the purchasing team to add new listings"), frappe.PermissionError)
		before = self.get_doc_before_save()
		locked = [
			self.meta.get_label(f.fieldname)
			for f in self.meta.fields
			if f.fieldname not in SUPPLIER_EDITABLE
			and f.fieldtype not in ("Section Break", "Column Break", "Tab Break")
			and before
			and str(before.get(f.fieldname) or "") != str(self.get(f.fieldname) or "")
			and f.fieldname != "last_synced_on"
		]
		if locked:
			frappe.throw(
				_("You can only change availability, quantity, cost, lead time and SKU (not {0})").format(
					", ".join(locked)
				),
				frappe.PermissionError,
			)


def on_doctype_update():
	frappe.db.add_unique(
		"Supplier Product",
		["supplier", "product", "product_variant"],
		constraint_name="unique_supplier_variant",
	)
	frappe.db.add_index("Supplier Product", ["product_variant", "is_active", "availability_status"])
