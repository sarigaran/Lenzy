import frappe
from frappe.utils import cint


def fulfilled_qty_by_item(sales_order: str, exclude_fulfilment: str | None = None) -> dict[str, int]:
	"""Qty per Sales Order Item already covered by non-cancelled fulfilments."""
	rows = frappe.db.sql(
		"""
		select fi.sales_order_item, sum(fi.qty)
		from `tabFulfilment Item` fi
		join `tabFulfilment` f on f.name = fi.parent and fi.parenttype = 'Fulfilment'
		where f.sales_order = %(so)s and f.status != 'Cancelled' and f.name != %(exclude)s
		group by fi.sales_order_item
		""",
		{"so": sales_order, "exclude": exclude_fulfilment or ""},
	)
	return {item: cint(qty) for item, qty in rows}
