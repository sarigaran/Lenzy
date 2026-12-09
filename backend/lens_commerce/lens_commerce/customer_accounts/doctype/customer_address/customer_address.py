import frappe
from frappe import _
from frappe.model.document import Document

from lens_commerce.utils.india import gstin_matches_state, is_valid_gstin, is_valid_pincode, normalize_mobile


class CustomerAddress(Document):
	def validate(self):
		self.country = "India"
		phone = normalize_mobile(self.phone)
		if not phone:
			frappe.throw(_("Enter a valid 10-digit Indian mobile number"))
		self.phone = phone
		self.pincode = (self.pincode or "").strip()
		if not is_valid_pincode(self.pincode):
			frappe.throw(_("Enter a valid 6-digit pincode"))
		self.validate_gstin()
		if self.is_deleted:
			self.is_default = 0

	def validate_gstin(self):
		if not self.gstin:
			return
		self.gstin = self.gstin.strip().upper()
		if not is_valid_gstin(self.gstin):
			frappe.throw(_("GSTIN {0} is not valid").format(self.gstin))
		if not gstin_matches_state(self.gstin, self.state):
			frappe.throw(_("GSTIN does not belong to {0}").format(self.state))

	def on_update(self):
		if self.is_default:
			# one default address per customer
			frappe.db.set_value(
				"Customer Address",
				{"customer": self.customer, "name": ("!=", self.name), "is_default": 1},
				"is_default",
				0,
			)

	def on_trash(self):
		if frappe.db.exists("Sales Order", {"shipping_address": self.name}) or frappe.db.exists(
			"Sales Order", {"billing_address": self.name}
		):
			frappe.throw(_("Address is used by an order. Mark it deleted instead."))


def on_doctype_update():
	frappe.db.add_index("Customer Address", ["customer", "is_deleted"])
