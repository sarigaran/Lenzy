import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import get_datetime

# fulfilment method -> legs allowed (Customer to Warehouse is for returns and always allowed)
ALLOWED_LEGS = {
	"From Stock": {"Warehouse to Customer"},
	"Direct Supplier Ship": {"Supplier to Customer"},
	"Via Warehouse": {"Supplier to Warehouse", "Warehouse to Customer"},
}


class Shipment(Document):
	def validate(self):
		self.tracking_number = (self.tracking_number or "").strip().upper()
		fulfilment = frappe.db.get_value(
			"Fulfilment",
			self.fulfilment,
			["sales_order", "fulfilment_method", "purchase_order"],
			as_dict=True,
		)
		if fulfilment.sales_order != self.sales_order:
			frappe.throw(
				_("Fulfilment {0} is not part of order {1}").format(self.fulfilment, self.sales_order)
			)
		if self.leg != "Customer to Warehouse" and self.leg not in ALLOWED_LEGS[fulfilment.fulfilment_method]:
			frappe.throw(
				_("Leg {0} is not valid for a {1} fulfilment").format(self.leg, fulfilment.fulfilment_method)
			)
		if self.leg.startswith("Supplier"):
			self.purchase_order = self.purchase_order or fulfilment.purchase_order
		if (
			self.dispatched_on
			and self.delivered_on
			and get_datetime(self.delivered_on) < get_datetime(self.dispatched_on)
		):
			frappe.throw(_("Delivery cannot be before dispatch"))
		self.tracking_events.sort(key=lambda e: get_datetime(e.event_time))
		for i, event in enumerate(self.tracking_events, start=1):
			event.idx = i


def on_doctype_update():
	frappe.db.add_index("Shipment", ["sales_order"])
