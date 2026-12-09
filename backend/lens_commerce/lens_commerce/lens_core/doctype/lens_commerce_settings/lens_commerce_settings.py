import frappe
from frappe import _
from frappe.model.document import Document

from lens_commerce.utils.india import gstin_matches_state, is_valid_gstin


class LensCommerceSettings(Document):
	def validate(self):
		self.validate_gstin()
		self.validate_non_negative()

	def validate_gstin(self):
		if not self.seller_gstin:
			return
		self.seller_gstin = self.seller_gstin.strip().upper()
		if not is_valid_gstin(self.seller_gstin):
			frappe.throw(_("Seller GSTIN {0} is not valid").format(self.seller_gstin))
		if self.seller_state and not gstin_matches_state(self.seller_gstin, self.seller_state):
			frappe.throw(_("Seller GSTIN does not belong to {0}").format(self.seller_state))

	def validate_non_negative(self):
		for field in (
			"min_shelf_life_days",
			"reservation_timeout_minutes",
			"rx_validity_months",
			"return_window_days",
			"free_shipping_threshold",
			"default_shipping_charge",
			"cod_max_order_value",
			"cod_charge",
		):
			if (self.get(field) or 0) < 0:
				frappe.throw(_("{0} cannot be negative").format(self.meta.get_label(field)))
		if self.min_customer_age is not None and self.min_customer_age < 18:
			frappe.throw(_("Minimum customer age cannot be below 18 (DPDP Act children's data rules)"))
		if self.active_payment_gateway and self.active_payment_gateway != "Manual":
			frappe.throw(_("Only the Manual gateway is implemented"))


def get_settings() -> "LensCommerceSettings":
	"""Cached single used by services."""
	return frappe.get_cached_doc("Lens Commerce Settings")
