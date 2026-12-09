import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

from lens_commerce.utils.allocation_checks import fulfilled_qty_by_item


class Fulfilment(Document):
	def validate(self):
		self.validate_source()
		self.validate_items()

	def validate_source(self):
		if self.source_type == "Own Stock":
			if self.fulfilment_method != "From Stock":
				frappe.throw(_("Own-stock fulfilments use the From Stock method"))
			if not self.warehouse:
				frappe.throw(_("Warehouse is required for own-stock fulfilment"))
			self.supplier = None
		else:
			if not self.supplier:
				frappe.throw(_("Supplier is required"))
			if self.fulfilment_method == "From Stock":
				frappe.throw(_("Supplier fulfilments must be Direct Supplier Ship or Via Warehouse"))
			if self.fulfilment_method == "Direct Supplier Ship":
				allowed = frappe.db.get_single_value(
					"Lens Commerce Settings", "allow_direct_supplier_shipping"
				)
				supports = frappe.db.get_value("Supplier", self.supplier, "supports_direct_shipping")
				if not (allowed and supports):
					frappe.throw(_("Direct shipping is not enabled for supplier {0}").format(self.supplier))
			if self.fulfilment_method == "Via Warehouse" and not self.warehouse:
				frappe.throw(_("Receiving warehouse is required for Via Warehouse fulfilment"))

	def validate_items(self):
		so_items = {
			d.name: d
			for d in frappe.get_all(
				"Sales Order Item",
				filters={"parent": self.sales_order, "parenttype": "Sales Order"},
				fields=["name", "product_variant", "qty"],
			)
		}
		already = fulfilled_qty_by_item(self.sales_order, exclude_fulfilment=self.name)
		in_this = {}
		for row in self.items:
			item = so_items.get(row.sales_order_item)
			if not item:
				frappe.throw(_("Row {0}: item is not part of order {1}").format(row.idx, self.sales_order))
			if row.product_variant != item.product_variant:
				frappe.throw(_("Row {0}: variant does not match the order item").format(row.idx))
			if cint(row.qty) <= 0:
				frappe.throw(_("Row {0}: quantity must be greater than 0").format(row.idx))
			in_this[row.sales_order_item] = in_this.get(row.sales_order_item, 0) + cint(row.qty)
			if already.get(row.sales_order_item, 0) + in_this[row.sales_order_item] > cint(item.qty):
				frappe.throw(_("Row {0}: quantity exceeds what remains to fulfil").format(row.idx))
			if row.stock_batch:
				batch_variant = frappe.db.get_value("Stock Batch", row.stock_batch, "product_variant")
				if batch_variant != row.product_variant:
					frappe.throw(_("Row {0}: batch is for a different variant").format(row.idx))


def on_doctype_update():
	frappe.db.add_index("Fulfilment", ["supplier", "status"])
