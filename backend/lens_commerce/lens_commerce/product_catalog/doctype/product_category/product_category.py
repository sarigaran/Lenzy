import frappe
from frappe import _
from frappe.utils.nestedset import NestedSet

from lens_commerce.utils.common import set_slug


class ProductCategory(NestedSet):
	nsm_parent_field = "parent_product_category"

	def validate(self):
		set_slug(self, "category_name")
		if self.parent_product_category and not frappe.db.get_value(
			"Product Category", self.parent_product_category, "is_group"
		):
			frappe.throw(_("Parent category {0} must be a group").format(self.parent_product_category))
		if not self.is_group and self.has_children():
			frappe.throw(_("Category with sub-categories must remain a group"))

	def has_children(self):
		return bool(frappe.db.exists("Product Category", {"parent_product_category": self.name}))

	def on_update(self):
		super().on_update()

	def on_trash(self):
		if frappe.db.exists("Product", {"category": self.name}):
			frappe.throw(_("Category has products and cannot be deleted"))
		super().on_trash()
