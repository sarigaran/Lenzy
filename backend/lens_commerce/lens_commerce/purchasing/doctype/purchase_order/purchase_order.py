import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, getdate

from lens_commerce.suppliers.doctype.supplier.supplier import assert_supplier_can_supply

SHIP_TO_RULES = {
	"Drop Ship": "Customer",
	"Back-to-Back": "Warehouse",
	"Stock Replenishment": "Warehouse",
}


class PurchaseOrder(Document):
	def validate(self):
		if self.docstatus == 0:
			assert_supplier_can_supply(self.supplier)
		self.validate_ship_to()
		self.validate_items()

	def validate_ship_to(self):
		expected = SHIP_TO_RULES[self.po_type]
		if self.ship_to_type != expected:
			frappe.throw(_("{0} purchase orders must ship to {1}").format(self.po_type, expected))
		if self.po_type in ("Drop Ship", "Back-to-Back") and not self.sales_order:
			frappe.throw(_("{0} purchase orders need a Sales Order").format(self.po_type))
		if self.ship_to_type == "Warehouse":
			if not self.ship_to_warehouse:
				frappe.throw(_("Ship-to warehouse is required"))
			wh_type = frappe.db.get_value("Warehouse", self.ship_to_warehouse, "warehouse_type")
			if wh_type not in ("Business", "Quarantine"):
				frappe.throw(_("Purchase orders can only ship to a business warehouse"))
			self.ship_to_address_snapshot = None
		else:
			self.ship_to_warehouse = None
			if not frappe.db.get_value("Supplier", self.supplier, "supports_direct_shipping"):
				frappe.throw(_("Supplier {0} does not support direct shipping").format(self.supplier))
			if self.docstatus == 0 and self.sales_order:
				self.ship_to_address_snapshot = frappe.db.get_value(
					"Sales Order", self.sales_order, "shipping_address_snapshot"
				)

	def validate_items(self):
		total = 0
		for row in self.items:
			qty, confirmed = cint(row.qty), cint(row.confirmed_qty)
			dispatched, received = cint(row.dispatched_qty), cint(row.received_qty)
			if qty <= 0:
				frappe.throw(_("Row {0}: quantity must be greater than 0").format(row.idx))
			if flt(row.unit_cost) < 0:
				frappe.throw(_("Row {0}: unit cost cannot be negative").format(row.idx))
			if not 0 <= confirmed <= qty:
				frappe.throw(_("Row {0}: confirmed quantity must be between 0 and {1}").format(row.idx, qty))
			if dispatched > (confirmed or qty):
				frappe.throw(_("Row {0}: dispatched quantity exceeds confirmed quantity").format(row.idx))
			if received > dispatched:
				frappe.throw(_("Row {0}: received quantity exceeds dispatched quantity").format(row.idx))
			if (
				row.manufacturing_date
				and row.expiry_date
				and getdate(row.expiry_date) <= getdate(row.manufacturing_date)
			):
				frappe.throw(_("Row {0}: expiry must be after manufacturing date").format(row.idx))
			row.amount = flt(qty * flt(row.unit_cost), 2)
			total += row.amount
		self.total_cost = flt(total, 2)

	def before_update_after_submit(self):
		"""Suppliers change submitted POs only through the confirm / reject / dispatch actions."""
		from lens_commerce.permissions import is_supplier_only_user

		if is_supplier_only_user() and not self.flags.via_purchasing:
			frappe.throw(
				_("Use the Confirm, Reject or Add Dispatch actions to update this purchase order"),
				frappe.PermissionError,
			)

	def on_submit(self):
		self.db_set("status", "Sent")

	def on_cancel(self):
		if self.status in ("Dispatched", "Partially Received", "Received"):
			frappe.throw(_("Goods already dispatched; cancel is not allowed"))
		self.db_set("status", "Cancelled")


def on_doctype_update():
	frappe.db.add_index("Purchase Order", ["supplier", "status"])
