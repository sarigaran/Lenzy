import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from lens_commerce.services import pricing
from lens_commerce.utils.line_items import validate_line_items

MAX_QTY_PER_LINE = 20


class SalesOrder(Document):
	def validate(self):
		self.validate_status_change()
		validate_line_items(self.items, self.customer, max_qty=MAX_QTY_PER_LINE)
		self.validate_addresses()
		self.validate_prescription()
		if self.docstatus == 0:
			self.snapshot_addresses()
			self.set_item_prices()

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
		"""Server-side pricing; client-sent prices and totals are always overwritten."""
		q = pricing.quote(
			[
				{"key": i, "product": r.product, "product_variant": r.product_variant, "qty": r.qty}
				for i, r in enumerate(self.items)
			],
			customer=self.customer,
			coupon_code=self.coupon,
			place_of_supply_state=self.place_of_supply_state,
			payment_method=self.payment_method,
			strict=bool(self.flags.strict_pricing),
		)
		self.coupon = q.coupon
		for row, line in zip(self.items, q.lines, strict=True):
			row.sku = frappe.get_cached_value("Product Variant", row.product_variant, "sku")
			row.mrp = line.mrp
			row.unit_price = line.unit_price
			row.gst_rate = line.gst_rate
			row.discount_amount = line.discount_amount
			row.amount = line.amount
			row.taxable_value = line.taxable_value
			row.tax_amount = line.tax_amount
		for f in (
			"subtotal",
			"discount_amount",
			"taxable_amount",
			"cgst_amount",
			"sgst_amount",
			"igst_amount",
			"shipping_charge",
			"cod_charge",
			"grand_total",
		):
			self.set(f, getattr(q, f))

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

	def before_cancel(self):
		# document cancel would skip stock release, PO cancellation and refunds
		frappe.throw(
			_("Cancel orders with Actions > Change Status > Cancelled; the order record stays submitted"),
			frappe.ValidationError,
		)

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
