import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

CHECKLIST = ("legible", "within_validity", "prescriber_details_present", "values_match_order")


class PrescriptionVerification(Document):
	def validate(self):
		if self.status == "Approved":
			# order match only applies when the verification is tied to an order
			required = (
				CHECKLIST if self.sales_order else tuple(f for f in CHECKLIST if f != "values_match_order")
			)
			missing = [self.meta.get_label(f) for f in required if not self.get(f)]
			if missing:
				frappe.throw(_("Complete the checklist before approving: {0}").format(", ".join(missing)))
		if self.status in ("Rejected", "Needs Info") and not self.notes:
			frappe.throw(_("Add notes explaining the decision"))
		if self.has_value_changed("status") and self.status in ("Approved", "Rejected"):
			self.decided_on = now_datetime()
			self.verifier = frappe.session.user
		if self.sales_order:
			rx_customer = frappe.db.get_value("Prescription", self.prescription, "customer")
			if frappe.db.get_value("Sales Order", self.sales_order, "customer") != rx_customer:
				frappe.throw(_("Order and prescription belong to different customers"))
