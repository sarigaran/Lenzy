import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from lens_commerce.utils.common import ensure_unique_combination


class SupplierProduct(Document):
	def validate(self):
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


def on_doctype_update():
	frappe.db.add_unique(
		"Supplier Product",
		["supplier", "product", "product_variant"],
		constraint_name="unique_supplier_variant",
	)
	frappe.db.add_index("Supplier Product", ["product_variant", "is_active", "availability_status"])
