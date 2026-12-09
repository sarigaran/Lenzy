import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

from lens_commerce.utils.common import block_changes_after_insert, block_delete


class OrderStatusHistory(Document):
	def before_insert(self):
		self.changed_on = self.changed_on or now_datetime()
		self.changed_by = self.changed_by or frappe.session.user

	def validate(self):
		block_changes_after_insert(self)

	def on_trash(self):
		block_delete(self)


def on_doctype_update():
	frappe.db.add_index("Order Status History", ["sales_order", "changed_on"])
