import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, now_datetime

from lens_commerce.utils.common import block_changes_after_insert, block_delete


class StockMovement(Document):
	def before_insert(self):
		self.posting_datetime = self.posting_datetime or now_datetime()
		self.posted_by = frappe.session.user

	def validate(self):
		block_changes_after_insert(self)
		if cint(self.qty) <= 0:
			frappe.throw(_("Quantity must be greater than 0"))
		if self.from_bucket == self.to_bucket:
			frappe.throw(_("From and To buckets must differ"))
		batch = frappe.db.get_value(
			"Stock Batch", self.stock_batch, ["product_variant", "warehouse"], as_dict=True
		)
		if batch.product_variant != self.product_variant:
			frappe.throw(_("Batch {0} is not for variant {1}").format(self.stock_batch, self.product_variant))
		if self.movement_type != "Transfer" and batch.warehouse != self.warehouse:
			frappe.throw(_("Batch {0} is not in warehouse {1}").format(self.stock_batch, self.warehouse))

	def on_trash(self):
		block_delete(self)


def on_doctype_update():
	frappe.db.add_index("Stock Movement", ["stock_batch", "posting_datetime"])
	frappe.db.add_index("Stock Movement", ["reference_doctype", "reference_name"])
