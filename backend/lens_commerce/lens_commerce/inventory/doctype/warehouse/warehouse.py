import frappe
from frappe import _
from frappe.model.document import Document


class Warehouse(Document):
	def validate(self):
		if self.warehouse_type == "Supplier" and not self.supplier:
			frappe.throw(_("Supplier is required for a supplier warehouse"))
		if self.warehouse_type != "Supplier":
			self.supplier = None
		if self.warehouse_type in ("Quarantine", "Transit"):
			self.is_sellable = 0

	def on_trash(self):
		if frappe.db.exists("Stock Batch", {"warehouse": self.name}):
			frappe.throw(_("Warehouse has stock history and cannot be deleted. Deactivate it instead."))
