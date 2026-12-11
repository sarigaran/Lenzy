"""Pricing: the single source of truth for unit prices, coupons, shipping, COD fee and GST split.

All storefront prices are GST-inclusive. For every line:
	amount        = unit_price * qty - discount          (inclusive)
	taxable_value = amount / (1 + gst_rate / 100)
	tax_amount    = amount - taxable_value
Shipping and COD charges are ancillary to the goods (composite supply), so they are taxed at the
highest GST rate in the order, also inclusive. Intra-state supply (place of supply == seller state)
splits tax into CGST + SGST; inter-state supply is IGST. Without a place of supply (cart view)
no split is computed.

Callers never pass prices in; `quote()` looks everything up from the catalogue.
"""

from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.utils import cint, flt, fmt_money, getdate, today

from lens_commerce.exceptions import CouponError

PAYMENT_METHODS = ("COD", "Prepaid", "Bank Transfer")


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


# ------------------------------------------------------------------ quote model
@dataclass
class LineQuote:
	key: str  # caller's row id (cart item / order item name or idx)
	product: str
	product_variant: str
	qty: int
	mrp: float = 0
	unit_price: float = 0
	gross: float = 0  # unit_price * qty
	discount_amount: float = 0
	amount: float = 0
	gst_rate: float = 0
	taxable_value: float = 0
	tax_amount: float = 0


@dataclass
class Quote:
	lines: list[LineQuote] = field(default_factory=list)
	coupon: str | None = None
	coupon_error: str | None = None
	free_shipping: bool = False
	mrp_total: float = 0
	subtotal: float = 0
	discount_amount: float = 0
	shipping_charge: float = 0
	cod_charge: float = 0
	cod_available: bool = False
	cod_unavailable_reason: str | None = None
	taxable_amount: float = 0
	tax_amount: float = 0
	cgst_amount: float = 0
	sgst_amount: float = 0
	igst_amount: float = 0
	grand_total: float = 0
	place_of_supply_state: str | None = None
	free_shipping_threshold: float = 0

	@property
	def is_intra_state(self) -> bool:
		return bool(self.place_of_supply_state) and self.place_of_supply_state == _settings().seller_state

	def as_dict(self) -> dict:
		return {
			"coupon": self.coupon,
			"coupon_error": self.coupon_error,
			"mrp_total": self.mrp_total,
			"savings_on_mrp": flt(max(self.mrp_total - self.subtotal, 0), 2),
			"subtotal": self.subtotal,
			"discount_amount": self.discount_amount,
			"shipping_charge": self.shipping_charge,
			"free_shipping": self.free_shipping,
			"free_shipping_threshold": self.free_shipping_threshold,
			"cod_charge": self.cod_charge,
			"cod_available": self.cod_available,
			"cod_unavailable_reason": self.cod_unavailable_reason,
			"taxable_amount": self.taxable_amount,
			"tax_amount": self.tax_amount,
			"gst": {
				"place_of_supply_state": self.place_of_supply_state,
				"type": None
				if not self.place_of_supply_state
				else ("CGST+SGST" if self.is_intra_state else "IGST"),
				"cgst": self.cgst_amount,
				"sgst": self.sgst_amount,
				"igst": self.igst_amount,
			},
			"grand_total": self.grand_total,
		}


def _settings():
	return frappe.get_cached_doc("Lens Commerce Settings")


# ------------------------------------------------------------------ coupons
def get_coupon_for_customer(code: str, customer: str | None, subtotal: float | None = None):
	"""Return the Coupon doc if `customer` may use it now, else raise CouponError with a reason."""
	code = (code or "").strip().upper()
	if not code or not frappe.db.exists("Coupon", code):
		raise CouponError(_("This coupon code is not valid"))
	coupon = frappe.get_cached_doc("Coupon", code)
	if not coupon.is_active:
		raise CouponError(_("This coupon code is not valid"))
	now = getdate(today())
	if getdate(coupon.valid_from) > now:
		raise CouponError(_("This coupon is not active yet"))
	if getdate(coupon.valid_to) < now:
		raise CouponError(_("This coupon has expired"))
	if subtotal is not None and flt(coupon.min_order_value) and flt(subtotal) < flt(coupon.min_order_value):
		raise CouponError(
			_("Add items worth {0} or more to use this coupon").format(
				fmt_money(coupon.min_order_value, 0, "INR")
			)
		)
	if cint(coupon.usage_limit_total) and coupon_usage(code) >= cint(coupon.usage_limit_total):
		raise CouponError(_("This coupon has reached its usage limit"))
	if customer:
		if cint(coupon.usage_limit_per_customer) and coupon_usage(code, customer) >= cint(
			coupon.usage_limit_per_customer
		):
			raise CouponError(_("You have already used this coupon"))
		if coupon.first_order_only and frappe.db.exists(
			"Sales Order", {"customer": customer, "docstatus": 1, "status": ("!=", "Cancelled")}
		):
			raise CouponError(_("This coupon is only for your first order"))
	return coupon


def coupon_usage(code: str, customer: str | None = None) -> int:
	"""Submitted, non-cancelled orders that used the coupon."""
	filters = {"coupon": code, "docstatus": 1, "status": ("!=", "Cancelled")}
	if customer:
		filters["customer"] = customer
	return frappe.db.count("Sales Order", filters)


def _coupon_eligible(coupon, product: str) -> bool:
	brands = {r.brand for r in coupon.applicable_brands or []}
	categories = {r.product_category for r in coupon.applicable_categories or []}
	products = {r.product for r in coupon.applicable_products or []}
	if not (brands or categories or products):
		return True
	p = frappe.get_cached_value("Product", product, ["brand", "category"], as_dict=True)
	return product in products or p.brand in brands or p.category in categories


def _distribute(total: float, lines: list[LineQuote]) -> None:
	"""Split `total` discount across lines pro-rata to gross; last line absorbs rounding."""
	base = sum(line.gross for line in lines)
	if not lines or base <= 0:
		return
	remaining = flt(total, 2)
	for i, line in enumerate(lines):
		share = remaining if i == len(lines) - 1 else flt(total * line.gross / base, 2)
		share = min(share, line.gross)
		line.discount_amount = flt(line.discount_amount + share, 2)
		remaining = flt(remaining - share, 2)


# ------------------------------------------------------------------ quote
def _split_inclusive(amount: float, rate: float) -> tuple[float, float]:
	taxable = flt(amount / (1 + flt(rate) / 100), 2)
	return taxable, flt(amount - taxable, 2)


def quote(
	items: list[dict],
	customer: str | None = None,
	coupon_code: str | None = None,
	place_of_supply_state: str | None = None,
	payment_method: str | None = None,
	strict: bool = False,
) -> Quote:
	"""Price `items` ([{key, product, product_variant, qty}]).

	Lenient mode (cart view, staff-entered orders) drops an unusable coupon and reports it in
	`coupon_error`. `strict` (applying a code, placing an order) raises CouponError instead, and
	refuses COD when it is not available for this order.
	"""
	settings = _settings()
	q = Quote(place_of_supply_state=place_of_supply_state)
	q.free_shipping_threshold = flt(settings.free_shipping_threshold)

	for item in items:
		price = get_unit_price(item["product_variant"])
		qty = cint(item["qty"])
		q.lines.append(
			LineQuote(
				key=str(item.get("key") or ""),
				product=item["product"],
				product_variant=item["product_variant"],
				qty=qty,
				mrp=price.mrp,
				unit_price=price.selling_price,
				gross=flt(price.selling_price * qty, 2),
				gst_rate=price.gst_rate,
			)
		)
	q.subtotal = flt(sum(line.gross for line in q.lines), 2)
	q.mrp_total = flt(sum(line.mrp * line.qty for line in q.lines), 2)

	if coupon_code and q.lines:
		try:
			coupon = get_coupon_for_customer(coupon_code, customer, q.subtotal)
			_apply_coupon(q, coupon)
		except CouponError as e:
			if strict:
				raise
			q.coupon, q.coupon_error = None, str(e)
			for line in q.lines:
				line.discount_amount = 0
	q.discount_amount = flt(sum(line.discount_amount for line in q.lines), 2)

	goods = flt(q.subtotal - q.discount_amount, 2)
	if not q.lines or q.free_shipping or (q.free_shipping_threshold and goods >= q.free_shipping_threshold):
		q.shipping_charge = 0
	else:
		q.shipping_charge = flt(settings.default_shipping_charge, 2)

	_set_cod(q, settings, goods)
	if payment_method == "COD":
		if strict and not q.cod_available:
			frappe.throw(q.cod_unavailable_reason or _("Cash on delivery is not available"))
		q.cod_charge = flt(settings.cod_charge, 2) if cint(settings.cod_enabled) else 0

	_set_taxes(q)
	q.grand_total = flt(goods + q.shipping_charge + q.cod_charge, 2)
	return q


def _apply_coupon(q: Quote, coupon) -> None:
	eligible = [line for line in q.lines if _coupon_eligible(coupon, line.product)]
	if not eligible:
		raise CouponError(_("This coupon does not apply to the items in your cart"))
	eligible_total = flt(sum(line.gross for line in eligible), 2)
	if coupon.discount_type == "Percentage":
		discount = flt(eligible_total * flt(coupon.discount_value) / 100, 2)
		if flt(coupon.max_discount_amount):
			discount = min(discount, flt(coupon.max_discount_amount))
		_distribute(discount, eligible)
	elif coupon.discount_type == "Fixed Amount":
		_distribute(min(flt(coupon.discount_value), eligible_total), eligible)
	else:
		q.free_shipping = True
	q.coupon = coupon.name


def _set_cod(q: Quote, settings, goods: float) -> None:
	if not cint(settings.cod_enabled):
		q.cod_unavailable_reason = _("Cash on delivery is not available right now")
	elif flt(settings.cod_max_order_value) and goods + q.shipping_charge + flt(settings.cod_charge) > flt(
		settings.cod_max_order_value
	):
		q.cod_unavailable_reason = _("Cash on delivery is available for orders up to {0}").format(
			fmt_money(settings.cod_max_order_value, 0, "INR")
		)
	else:
		q.cod_available = True


def _set_taxes(q: Quote) -> None:
	for line in q.lines:
		line.amount = flt(line.gross - line.discount_amount, 2)
		line.taxable_value, line.tax_amount = _split_inclusive(line.amount, line.gst_rate)

	ancillary = flt(q.shipping_charge + q.cod_charge, 2)
	ancillary_rate = max((line.gst_rate for line in q.lines), default=0)
	ancillary_taxable, ancillary_tax = _split_inclusive(ancillary, ancillary_rate)

	q.taxable_amount = flt(sum(line.taxable_value for line in q.lines) + ancillary_taxable, 2)
	q.tax_amount = flt(sum(line.tax_amount for line in q.lines) + ancillary_tax, 2)
	q.cgst_amount = q.sgst_amount = q.igst_amount = 0
	if not q.place_of_supply_state:
		return
	if q.is_intra_state:
		q.cgst_amount = flt(q.tax_amount / 2, 2)
		q.sgst_amount = flt(q.tax_amount - q.cgst_amount, 2)
	else:
		q.igst_amount = q.tax_amount


def validate_payment_method(payment_method: str) -> str:
	if payment_method not in PAYMENT_METHODS:
		frappe.throw(_("Choose a payment method"))
	if payment_method != "COD":
		# online gateways arrive with payments.initiate (future phase)
		frappe.throw(_("Only cash on delivery is available right now"))
	return payment_method
