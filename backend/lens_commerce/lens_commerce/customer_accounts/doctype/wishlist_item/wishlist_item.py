import frappe
from frappe.model.document import Document
from frappe.utils import now_datetime

from lens_commerce.utils.common import ensure_unique_combination


class WishlistItem(Document):
	def validate(self):
		ensure_unique_combination(self, ["customer", "product"], "Wishlist item")
		self.added_on = self.added_on or now_datetime()


def on_doctype_update():
	frappe.db.add_unique("Wishlist Item", ["customer", "product"], constraint_name="unique_customer_product")
