import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from lens_commerce.services.pricing import get_unit_price
from lens_commerce.utils.line_items import validate_line_items

MAX_QTY_PER_LINE = 20


class ShoppingCart(Document):
	def validate(self):
		if self.status == "Active" and frappe.db.exists(
			"Shopping Cart", {"customer": self.customer, "status": "Active", "name": ("!=", self.name)}
		):
			frappe.throw(_("Customer already has an active cart"))
		validate_line_items(self.items, self.customer, max_qty=MAX_QTY_PER_LINE)
		self.set_amounts()
		self.last_activity_on = now_datetime()

	def set_amounts(self):
		"""Line prices from the pricing service. Coupon/shipping/tax are applied by the cart service (Phase 6)."""
		subtotal = 0
		for row in self.items:
			price = get_unit_price(row.product_variant)
			row.unit_price = price.selling_price
			row.amount = flt(price.selling_price * row.qty, 2)
			subtotal += row.amount
		self.subtotal = flt(subtotal, 2)
		self.grand_total = flt(self.subtotal - flt(self.discount_amount) + flt(self.shipping_charge), 2)


def on_doctype_update():
	frappe.db.add_index("Shopping Cart", ["customer", "status"])
