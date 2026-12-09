import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

IMPLEMENTED_GATEWAYS = ("Manual",)


class PaymentRecord(Document):
	def validate(self):
		if flt(self.amount) <= 0:
			frappe.throw(_("Amount must be greater than 0"))
		if self.gateway not in IMPLEMENTED_GATEWAYS:
			frappe.throw(_("Gateway {0} is not available yet").format(self.gateway))
		so = frappe.db.get_value(
			"Sales Order", self.sales_order, ["customer", "grand_total", "docstatus"], as_dict=True
		)
		if so.docstatus == 2:
			frappe.throw(_("Cannot record payment against a cancelled order"))
		self.customer = so.customer
		if flt(self.amount) > flt(so.grand_total):
			frappe.throw(_("Payment exceeds order total {0}").format(so.grand_total))

	def on_submit(self):
		if self.status == "Initiated":
			self.db_set("status", "Pending")

	def on_cancel(self):
		if frappe.db.exists("Refund Record", {"payment_record": self.name, "docstatus": 1}):
			frappe.throw(_("Payment has refunds and cannot be cancelled"))
		self.db_set("status", "Cancelled")
