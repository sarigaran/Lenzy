import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, today, validate_email_address

from lens_commerce.utils.india import gstin_matches_state, is_valid_gstin, is_valid_pan


class Supplier(Document):
	def validate(self):
		self.supplier_code = (self.supplier_code or "").strip().upper()
		validate_email_address(self.email, throw=True)
		if self.gstin:
			self.gstin = self.gstin.strip().upper()
			if not is_valid_gstin(self.gstin):
				frappe.throw(_("GSTIN {0} is not valid").format(self.gstin))
			if self.state and not gstin_matches_state(self.gstin, self.state):
				frappe.throw(_("GSTIN does not belong to {0}").format(self.state))
		if self.pan:
			self.pan = self.pan.strip().upper()
			if not is_valid_pan(self.pan):
				frappe.throw(_("PAN {0} is not valid").format(self.pan))
			if self.gstin and self.gstin[2:12] != self.pan:
				frappe.throw(_("PAN does not match GSTIN"))
		if self.is_new() and getdate(self.license_valid_till) < getdate(today()):
			frappe.throw(_("Medical device licence has already expired"))
		self.validate_portal_users()

	def validate_portal_users(self):
		for row in self.portal_users:
			other = frappe.db.sql(
				"""select parent from `tabSupplier Portal User`
				where user=%s and parenttype='Supplier' and parent!=%s limit 1""",
				(row.user, self.name),
			)
			if other:
				frappe.throw(_("User {0} is already linked to supplier {1}").format(row.user, other[0][0]))

	def on_update(self):
		"""Portal users need the Supplier User role; record scoping is done in permissions.py."""
		for row in self.portal_users:
			if "Supplier User" not in frappe.get_roles(row.user):
				frappe.get_doc("User", row.user).add_roles("Supplier User")

	def is_license_valid(self, on_date=None) -> bool:
		return getdate(self.license_valid_till) >= getdate(on_date or today())


def assert_supplier_can_supply(supplier: str):
	"""Raise if supplier is inactive or its medical device licence has expired."""
	doc = frappe.get_cached_doc("Supplier", supplier)
	if not doc.is_active:
		frappe.throw(_("Supplier {0} is inactive").format(supplier))
	if not doc.is_license_valid():
		frappe.throw(
			_("Supplier {0}'s medical device licence expired on {1}").format(supplier, doc.license_valid_till)
		)
