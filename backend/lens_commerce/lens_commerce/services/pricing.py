"""Price lookup. Single source of truth for unit prices (extended in Phase 6 with coupons, GST split, shipping)."""

from dataclasses import dataclass

import frappe
from frappe.utils import flt


@dataclass(frozen=True)
class UnitPrice:
	mrp: float
	selling_price: float
	gst_rate: float


def get_unit_price(product_variant: str) -> UnitPrice:
	variant = frappe.get_cached_value(
		"Product Variant", product_variant, ["product", "mrp", "selling_price"], as_dict=True
	)
	product = frappe.get_cached_value(
		"Product", variant.product, ["mrp", "selling_price", "gst_rate"], as_dict=True
	)
	return UnitPrice(
		mrp=flt(variant.mrp or product.mrp, 2),
		selling_price=flt(variant.selling_price or product.selling_price, 2),
		gst_rate=flt(product.gst_rate),
	)
