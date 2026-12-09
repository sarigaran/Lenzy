import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from lens_commerce.services.pricing import get_unit_price
from lens_commerce.utils.line_items import validate_line_items

MAX_QTY_PER_LINE = 20


class SalesOrder(Document):
	def validate(self):
		self.validate_status_change()
		validate_line_items(self.items, self.customer, max_qty=MAX_QTY_PER_LINE)
		self.validate_addresses()
		self.validate_prescription()
		if self.docstatus == 0:
			self.set_item_prices()
			self.snapshot_addresses()

	def validate_status_change(self):
		"""Status is owned by services.order_state_machine (Phase 10)."""
		if self.is_new():
			if self.status not in (None, "", "Pending") and not self.flags.status_transition:
				frappe.throw(_("New orders start as Pending"))
			return
		if self.has_value_changed("status") and not self.flags.status_transition:
			frappe.throw(_("Order status can only change through an order transition"))

	def validate_addresses(self):
		for field in ("shipping_address", "billing_address"):
			address = self.get(field)
			if not address:
				continue
			if frappe.db.get_value("Customer Address", address, "customer") != self.customer:
				frappe.throw(_("{0} does not belong to this customer").format(self.meta.get_label(field)))

	def validate_prescription(self):
		if (
			self.prescription
			and frappe.db.get_value("Prescription", self.prescription, "customer") != self.customer
		):
			frappe.throw(_("Prescription belongs to another customer"))

	def set_item_prices(self):
		"""Server-side pricing; never trust client prices. GST split, coupons and shipping arrive in Phase 6."""
		subtotal = 0
		for row in self.items:
			price = get_unit_price(row.product_variant)
			row.mrp = price.mrp
			row.unit_price = price.selling_price
			row.gst_rate = price.gst_rate
			row.amount = flt(price.selling_price * row.qty - flt(row.discount_amount), 2)
			# prices are GST-inclusive: taxable = amount / (1 + rate)
			row.taxable_value = flt(row.amount / (1 + price.gst_rate / 100), 2)
			row.tax_amount = flt(row.amount - row.taxable_value, 2)
			subtotal += flt(price.selling_price * row.qty, 2)
		self.subtotal = flt(subtotal, 2)
		self.discount_amount = flt(sum(flt(r.discount_amount) for r in self.items), 2)
		self.taxable_amount = flt(sum(r.taxable_value for r in self.items), 2)
		self.grand_total = flt(
			self.subtotal - self.discount_amount + flt(self.shipping_charge) + flt(self.cod_charge), 2
		)

	def snapshot_addresses(self):
		for field, snap in (
			("shipping_address", "shipping_address_snapshot"),
			("billing_address", "billing_address_snapshot"),
		):
			if self.get(field):
				self.set(snap, format_address(self.get(field)))
		if self.shipping_address:
			self.place_of_supply_state = frappe.db.get_value(
				"Customer Address", self.shipping_address, "state"
			)

	def before_submit(self):
		if flt(self.grand_total) <= 0:
			frappe.throw(_("Order total must be greater than 0"))

	def on_trash(self):
		if self.docstatus == 0 and frappe.db.exists("Payment Record", {"sales_order": self.name}):
			frappe.throw(_("Order has payments and cannot be deleted"))


def format_address(address: str) -> str:
	a = frappe.db.get_value(
		"Customer Address",
		address,
		[
			"full_name",
			"phone",
			"address_line1",
			"address_line2",
			"landmark",
			"city",
			"state",
			"pincode",
			"gstin",
		],
		as_dict=True,
	)
	lines = [
		a.full_name,
		a.address_line1,
		a.address_line2,
		a.landmark and f"Landmark: {a.landmark}",
		f"{a.city}, {a.state} - {a.pincode}",
		f"Phone: {a.phone}",
		a.gstin and f"GSTIN: {a.gstin}",
	]
	return "\n".join(line for line in lines if line)


def on_doctype_update():
	frappe.db.add_index("Sales Order", ["customer", "order_date"])
