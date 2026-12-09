import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate

_CODE_RE = re.compile(r"^[A-Z0-9-]{4,20}$")


class Coupon(Document):
	def before_insert(self):
		# naming (field:code) runs after before_insert but before validate
		self.normalize_code()

	def before_validate(self):
		self.normalize_code()

	def normalize_code(self):
		if self.code:
			self.code = self.code.strip().upper()

	def validate(self):
		if not _CODE_RE.match(self.code or ""):
			frappe.throw(_("Coupon code must be 4-20 characters: letters, numbers or hyphens"))
		if getdate(self.valid_to) < getdate(self.valid_from):
			frappe.throw(_("Valid To cannot be before Valid From"))
		self.validate_discount()

	def validate_discount(self):
		value = flt(self.discount_value)
		if self.discount_type == "Percentage":
			if not 0 < value <= 100:
				frappe.throw(_("Percentage discount must be between 0 and 100"))
		elif self.discount_type == "Fixed Amount":
			if value <= 0:
				frappe.throw(_("Fixed discount must be greater than 0"))
			self.max_discount_amount = 0
		else:  # Free Shipping
			self.discount_value = 0
			self.max_discount_amount = 0
