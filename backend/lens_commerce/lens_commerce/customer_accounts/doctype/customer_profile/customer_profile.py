import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_years, getdate, now_datetime, today

from lens_commerce.utils.india import normalize_mobile


class CustomerProfile(Document):
	def validate(self):
		self.validate_mobile()
		self.validate_age()
		self.validate_default_addresses()
		self.track_marketing_consent()
		self.customer_since = self.customer_since or today()

	def validate_mobile(self):
		mobile = normalize_mobile(self.mobile)
		if not mobile:
			frappe.throw(_("Enter a valid 10-digit Indian mobile number"))
		self.mobile = mobile

	def validate_age(self):
		if not self.date_of_birth:
			return
		dob = getdate(self.date_of_birth)
		if dob > getdate(today()):
			frappe.throw(_("Date of birth cannot be in the future"))
		min_age = frappe.db.get_single_value("Lens Commerce Settings", "min_customer_age") or 18
		if getdate(add_years(dob, min_age)) > getdate(today()):
			frappe.throw(_("Customers must be at least {0} years old").format(min_age))

	def validate_default_addresses(self):
		for field in ("default_shipping_address", "default_billing_address"):
			address = self.get(field)
			if not address:
				continue
			owner, deleted = frappe.db.get_value("Customer Address", address, ["customer", "is_deleted"])
			if owner != self.name or deleted:
				frappe.throw(
					_("{0} must be one of this customer's addresses").format(self.meta.get_label(field))
				)

	def track_marketing_consent(self):
		before = self.get_doc_before_save()
		was = before.marketing_consent if before else 0
		if self.marketing_consent and not was:
			self.marketing_consent_at = now_datetime()
		elif not self.marketing_consent:
			self.marketing_consent_at = None

	def on_trash(self):
		frappe.throw(_("Customer profiles cannot be deleted. Use the data erasure process."))
