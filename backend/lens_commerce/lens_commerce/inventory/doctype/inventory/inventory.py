import frappe
from frappe import _
from frappe.model.document import Document

from lens_commerce.utils.common import ensure_unique_combination

QTY_FIELDS = ("available_qty", "reserved_qty", "sold_qty")


class Inventory(Document):
	def validate(self):
		ensure_unique_combination(
			self, ["product_variant", "warehouse"], "Inventory row for this SKU and warehouse"
		)
		for f in QTY_FIELDS:
			if (self.get(f) or 0) < 0:
				frappe.throw(_("{0} cannot be negative").format(self.meta.get_label(f)))
		if not self.is_new() and not self.flags.from_stock_ledger:
			for f in QTY_FIELDS:
				if self.has_value_changed(f):
					frappe.throw(_("Inventory quantities change only through stock movements"))


def on_doctype_update():
	frappe.db.add_unique(
		"Inventory", ["product_variant", "warehouse"], constraint_name="unique_variant_warehouse"
	)
