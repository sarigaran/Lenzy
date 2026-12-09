import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, getdate, today

from lens_commerce.utils.common import ensure_unique_combination

BUCKET_FIELDS = ("available_qty", "reserved_qty", "sold_qty", "expired_qty", "damaged_qty", "returned_qty")
NEAR_EXPIRY_DAYS = 90


class StockBatch(Document):
	def validate(self):
		self.batch_no = (self.batch_no or "").strip().upper()
		self.validate_dates()
		ensure_unique_combination(self, ["batch_no", "product_variant", "supplier"], "Batch")
		self.validate_quantities()
		self.status = self.compute_status()

	def validate_dates(self):
		mfg, exp = getdate(self.manufacturing_date), getdate(self.expiry_date)
		if mfg > getdate(today()):
			frappe.throw(_("Manufacturing date cannot be in the future"))
		if exp <= mfg:
			frappe.throw(_("Expiry date must be after manufacturing date"))
		if not self.is_new() and (
			self.has_value_changed("expiry_date") or self.has_value_changed("manufacturing_date")
		):
			if self.allocated_total() and not self.flags.from_stock_ledger:
				frappe.throw(_("Dates cannot change once stock from this batch has moved"))

	def validate_quantities(self):
		if cint(self.received_qty) <= 0:
			frappe.throw(_("Received quantity must be greater than 0"))
		for f in BUCKET_FIELDS:
			if cint(self.get(f)) < 0:
				frappe.throw(_("{0} cannot be negative").format(self.meta.get_label(f)))
		if self.allocated_total() > cint(self.received_qty):
			frappe.throw(_("Batch quantities exceed received quantity"))
		if not self.is_new() and not self.flags.from_stock_ledger:
			for f in BUCKET_FIELDS:
				if self.has_value_changed(f):
					frappe.throw(_("Batch quantities change only through stock movements"))

	def allocated_total(self) -> int:
		return sum(cint(self.get(f)) for f in BUCKET_FIELDS)

	def compute_status(self) -> str:
		if frappe.db.get_value("Warehouse", self.warehouse, "warehouse_type") == "Quarantine":
			return "Quarantined"
		exp = getdate(self.expiry_date)
		if exp < getdate(today()):
			return "Expired"
		if self.allocated_total() and cint(self.available_qty) == 0 and cint(self.reserved_qty) == 0:
			return "Depleted"
		if exp <= getdate(add_days(today(), NEAR_EXPIRY_DAYS)):
			return "Near Expiry"
		return "Active"

	def is_allocatable(self, min_shelf_life_days: int) -> bool:
		"""True when stock may be allocated to a customer order."""
		return (
			self.status in ("Active", "Near Expiry")
			and cint(self.available_qty) > 0
			and getdate(self.expiry_date) >= getdate(add_days(today(), min_shelf_life_days))
		)


def on_doctype_update():
	frappe.db.add_unique(
		"Stock Batch",
		["batch_no", "product_variant", "supplier"],
		constraint_name="unique_batch_variant_supplier",
	)
	frappe.db.add_index("Stock Batch", ["product_variant", "warehouse", "status", "expiry_date"])
