import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import validate_email_address

from lens_commerce.utils.india import normalize_mobile


class ContactEnquiry(Document):
	def validate(self):
		validate_email_address(self.email, throw=True)
		if self.mobile:
			mobile = normalize_mobile(self.mobile)
			if not mobile:
				frappe.throw(_("Enter a valid 10-digit Indian mobile number"))
			self.mobile = mobile
