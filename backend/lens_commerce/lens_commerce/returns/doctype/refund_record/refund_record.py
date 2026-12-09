import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class RefundRecord(Document):
	def validate(self):
		if flt(self.amount) <= 0:
			frappe.throw(_("Refund amount must be greater than 0"))
		payment = frappe.db.get_value(
			"Payment Record",
			self.payment_record,
			["sales_order", "amount", "status", "docstatus"],
			as_dict=True,
		)
		if payment.sales_order != self.sales_order:
			frappe.throw(_("Payment {0} is not for order {1}").format(self.payment_record, self.sales_order))
		if payment.docstatus != 1 or payment.status not in ("Captured", "Partially Refunded"):
			frappe.throw(_("Only captured payments can be refunded"))
		if (
			self.return_request
			and frappe.db.get_value("Return Request", self.return_request, "sales_order") != self.sales_order
		):
			frappe.throw(_("Return request is for a different order"))
		refunded = flt(
			frappe.db.sql(
				"""select coalesce(sum(amount), 0) from `tabRefund Record`
				where payment_record=%s and docstatus=1 and status!='Failed' and name!=%s""",
				(self.payment_record, self.name or ""),
			)[0][0]
		)
		refundable = flt(payment.amount) - refunded
		if flt(self.amount) > refundable + 0.001:
			frappe.throw(_("Refund exceeds refundable balance {0}").format(flt(refundable, 2)))
