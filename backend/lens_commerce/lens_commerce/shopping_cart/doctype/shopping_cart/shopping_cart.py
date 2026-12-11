import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from lens_commerce.services import pricing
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
		"""Cart totals from the pricing service. No address yet, so no GST split or COD fee."""
		q = pricing.quote(
			[
				{"key": i, "product": r.product, "product_variant": r.product_variant, "qty": r.qty}
				for i, r in enumerate(self.items)
			],
			customer=self.customer,
			coupon_code=self.coupon,
		)
		if self.coupon and not q.coupon:
			self.flags.coupon_error = q.coupon_error
		self.coupon = q.coupon
		for row, line in zip(self.items, q.lines, strict=True):
			row.unit_price = line.unit_price
			row.amount = line.gross
		self.subtotal = q.subtotal
		self.discount_amount = q.discount_amount
		self.tax_amount = q.tax_amount
		self.shipping_charge = q.shipping_charge
		self.grand_total = q.grand_total
		return q


def on_doctype_update():
	frappe.db.add_index("Shopping Cart", ["customer", "status"])
