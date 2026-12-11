import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_days, cint, get_datetime, getdate, today


class ReturnRequest(Document):
	def validate(self):
		so = frappe.db.get_value(
			"Sales Order", self.sales_order, ["customer", "docstatus", "status", "delivered_on"], as_dict=True
		)
		self.customer = so.customer
		if self.is_new():
			self.validate_eligibility(so)
		self.validate_items()

	def validate_eligibility(self, so):
		if so.docstatus != 1 or so.status not in ("Delivered", "Return Requested"):
			frappe.throw(_("Returns can be requested only for delivered orders"))
		window = cint(frappe.db.get_single_value("Lens Commerce Settings", "return_window_days")) or 7
		if not so.delivered_on or getdate(add_days(get_datetime(so.delivered_on), window)) < getdate(today()):
			frappe.throw(_("The {0}-day return window for this order has closed").format(window))

	def validate_items(self):
		items = {
			d.name: d
			for d in frappe.get_all(
				"Sales Order Item",
				filters={"parent": self.sales_order, "parenttype": "Sales Order"},
				fields=["name", "product_variant", "qty", "returned_qty"],
			)
		}
		pending = self.pending_return_qty()
		for row in self.items:
			item = items.get(row.sales_order_item)
			if not item:
				frappe.throw(_("Row {0}: item is not part of order {1}").format(row.idx, self.sales_order))
			row.product_variant = item.product_variant
			returnable = cint(item.qty) - cint(item.returned_qty) - pending.get(row.sales_order_item, 0)
			# quantities are fixed once requested; later steps only record what arrived and was accepted
			if self.is_new() and not 1 <= cint(row.qty) <= returnable:
				frappe.throw(_("Row {0}: you can return at most {1}").format(row.idx, max(returnable, 0)))
			if cint(row.received_qty) > cint(row.qty) or cint(row.accepted_qty) > cint(
				row.received_qty or row.qty
			):
				frappe.throw(_("Row {0}: accepted quantity exceeds requested quantity").format(row.idx))

	def pending_return_qty(self) -> dict[str, int]:
		"""Qty in other open return requests for the same order."""
		rows = frappe.db.sql(
			"""
			select ri.sales_order_item, sum(ri.qty) from `tabReturn Request Item` ri
			join `tabReturn Request` r on r.name = ri.parent and ri.parenttype = 'Return Request'
			where r.sales_order = %s and r.name != %s and r.status not in ('Rejected', 'Closed')
			group by ri.sales_order_item
			""",
			(self.sales_order, self.name or ""),
		)
		return {k: cint(v) for k, v in rows}
