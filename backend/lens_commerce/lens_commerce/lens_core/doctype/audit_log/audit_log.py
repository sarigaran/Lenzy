import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

from lens_commerce.utils.common import block_changes_after_insert, block_delete


class AuditLog(Document):
	def before_insert(self):
		self.timestamp = self.timestamp or now_datetime()
		self.user = self.user or frappe.session.user

	def validate(self):
		block_changes_after_insert(self)

	def on_trash(self):
		block_delete(self)


def on_doctype_update():
	frappe.db.add_index("Audit Log", ["reference_doctype", "reference_name"])
	frappe.db.add_index("Audit Log", ["user", "timestamp"])
