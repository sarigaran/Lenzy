import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from lens_commerce.utils.common import ensure_unique_combination


class Review(Document):
	def validate(self):
		if not 1 <= cint(self.rating) <= 5:
			frappe.throw(_("Rating must be between 1 and 5"))
		ensure_unique_combination(self, ["customer", "product"], "Review for this product")
		self.validate_verified_purchase()
		if self.has_value_changed("status") and self.status in ("Approved", "Rejected"):
			self.moderated_by = frappe.session.user

	def validate_verified_purchase(self):
		if not self.sales_order:
			return
		so = frappe.db.get_value("Sales Order", self.sales_order, ["customer", "docstatus"], as_dict=True)
		if not so or so.customer != self.customer or so.docstatus != 1:
			frappe.throw(_("Order {0} does not belong to this customer").format(self.sales_order))
		if not frappe.db.exists(
			"Sales Order Item",
			{"parent": self.sales_order, "parenttype": "Sales Order", "product": self.product},
		):
			frappe.throw(_("Order {0} does not contain this product").format(self.sales_order))

	def on_update(self):
		update_product_rating(self.product)

	def on_trash(self):
		frappe.enqueue(update_product_rating, product=self.product, enqueue_after_commit=True)


def update_product_rating(product: str):
	avg, count = frappe.db.sql(
		"""select avg(rating), count(*) from `tabReview` where product=%s and status='Approved'""",
		product,
	)[0]
	frappe.db.set_value(
		"Product", product, {"avg_rating": flt(avg, 1), "review_count": cint(count)}, update_modified=False
	)


def on_doctype_update():
	frappe.db.add_unique("Review", ["customer", "product"], constraint_name="unique_customer_product")
