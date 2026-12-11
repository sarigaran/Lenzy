"""Server cart for logged-in customers (guests keep a local cart that is merged after login).

The customer is always derived from the session by the API layer. Every mutation locks the cart
row, re-prices through services.pricing on save, and returns the serialised cart.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from lens_commerce.exceptions import OutOfStockError
from lens_commerce.services import catalog, pricing, rx_policy

MAX_QTY = 20
MAX_LINES = 30
LENS_PARAM_KEYS = ("sph", "cyl", "axis", "add", "bc", "dia", "color")


# ------------------------------------------------------------------ loading
def active_cart_name(customer: str, for_update: bool = False) -> str | None:
	return frappe.db.get_value(
		"Shopping Cart", {"customer": customer, "status": "Active"}, "name", for_update=for_update
	)


def get_cart(customer: str, create: bool = False, for_update: bool = False):
	name = active_cart_name(customer, for_update=for_update)
	if name:
		return frappe.get_doc("Shopping Cart", name)
	if not create:
		return None
	return frappe.get_doc({"doctype": "Shopping Cart", "customer": customer, "status": "Active", "items": []})


def _save(cart):
	cart.flags.ignore_permissions = True
	if cart.is_new():
		cart.insert()
	else:
		cart.save()
	return cart


# ------------------------------------------------------------------ mutations
def _variant_for_product(product: str, variant: str) -> str:
	row = frappe.db.get_value("Product Variant", variant, ["product", "is_active"], as_dict=True)
	if not row or row.product != product or not row.is_active:
		frappe.throw(_("This item is no longer available"), frappe.DoesNotExistError)
	return variant


def _check_available(variant: str):
	if not catalog.variant_offer(variant)["in_stock"]:
		frappe.throw(_("This lens power is out of stock right now"), OutOfStockError)


def _add_row(cart, product: str, variant: str, eye: str, qty: int, line_group: str, prescription=None):
	qty = cint(qty)
	if not 1 <= qty <= MAX_QTY:
		frappe.throw(_("Quantity must be between 1 and {0}").format(MAX_QTY))
	for row in cart.items:
		if row.product_variant == variant and row.eye == eye:
			row.qty = min(MAX_QTY, cint(row.qty) + qty)
			if prescription:
				row.prescription = prescription
			return row
	if len(cart.items) >= MAX_LINES:
		frappe.throw(_("Your cart is full. Remove an item to add more."))
	return cart.append(
		"items",
		{
			"product": product,
			"product_variant": variant,
			"eye": eye,
			"qty": qty,
			"line_group": line_group,
			"prescription": prescription,
		},
	)


def add_item(
	customer: str,
	slug: str,
	right: dict | None = None,
	left: dict | None = None,
	variant: str | None = None,
	qty: int | None = None,
	prescription: str | None = None,
):
	"""Lens: {slug, right: {params, qty}?, left: {params, qty}?}. Other products: {slug, variant, qty}."""
	product = catalog.get_published_product_name(slug)
	product_type = frappe.get_cached_value("Product", product, "product_type")
	if prescription:
		rx_policy.check_attachable(prescription, customer)
	cart = get_cart(customer, create=True, for_update=True)
	line_group = frappe.generate_hash(length=10)

	if product_type == "Contact Lens":
		eyes = [(eye, data) for eye, data in (("Right", right), ("Left", left)) if data]
		if not eyes:
			frappe.throw(_("Choose lens powers for at least one eye"))
		for eye, data in eyes:
			data = frappe._dict(data)
			params = {k: (data.get("params") or {}).get(k) for k in LENS_PARAM_KEYS}
			offer = catalog.resolve_variant(slug, **params)
			if not offer["in_stock"]:
				frappe.throw(
					_("{0} eye: this lens power is out of stock right now").format(eye), OutOfStockError
				)
			_add_row(cart, product, offer["variant"], eye, data.get("qty") or 1, line_group, prescription)
	else:
		if not variant:
			variant = frappe.db.get_value("Product Variant", {"product": product, "is_active": 1}, "name")
		_variant_for_product(product, variant)
		_check_available(variant)
		_add_row(cart, product, variant, "N/A", qty or 1, line_group)
	return _save(cart)


def _find_row(cart, line: str):
	for row in cart.items:
		if row.name == line:
			return row
	frappe.throw(_("Item not found in your cart"), frappe.DoesNotExistError)


def update_item(customer: str, line: str, qty: int):
	cart = get_cart(customer, for_update=True)
	if not cart:
		frappe.throw(_("Your cart is empty"), frappe.DoesNotExistError)
	qty = cint(qty)
	if not 1 <= qty <= MAX_QTY:
		frappe.throw(_("Quantity must be between 1 and {0}").format(MAX_QTY))
	_find_row(cart, line).qty = qty
	return _save(cart)


def remove_item(customer: str, line: str | None = None, line_group: str | None = None):
	cart = get_cart(customer, for_update=True)
	if not cart:
		return None
	if not line and not line_group:
		frappe.throw(_("Choose an item to remove"))
	cart.items = [
		r
		for r in cart.items
		if not ((line and r.name == line) or (line_group and r.line_group == line_group))
	]
	for i, row in enumerate(cart.items, start=1):
		row.idx = i
	return _save(cart)


def apply_coupon(customer: str, code: str):
	cart = get_cart(customer, for_update=True)
	if not cart or not cart.items:
		frappe.throw(_("Add items to your cart before applying a coupon"))
	q = pricing.quote(_quote_items(cart), customer=customer, coupon_code=code, strict=True)
	cart.coupon = q.coupon
	return _save(cart)


def remove_coupon(customer: str):
	cart = get_cart(customer, for_update=True)
	if cart:
		cart.coupon = None
		_save(cart)
	return cart


def merge_guest_cart(customer: str, items: list[dict]) -> tuple[object, list[dict]]:
	"""Merge lines from the browser's local cart. Unavailable lines are skipped and reported."""
	if not isinstance(items, list):
		frappe.throw(_("Invalid cart"))
	cart = get_cart(customer, create=True, for_update=True)
	skipped = []
	for raw in items[:MAX_LINES]:
		item = frappe._dict(raw if isinstance(raw, dict) else {})
		try:
			product = catalog.get_published_product_name(item.slug)
			variant = _variant_for_product(product, item.variant)
			_check_available(variant)
			is_lens = frappe.get_cached_value("Product", product, "product_type") == "Contact Lens"
			eye = item.eye if is_lens and item.eye in ("Right", "Left") else "N/A"
			if is_lens and eye == "N/A":
				raise frappe.ValidationError
			qty = min(max(cint(item.qty), 1), MAX_QTY)
			_add_row(cart, product, variant, eye, qty, item.line_group or frappe.generate_hash(length=10))
		except (frappe.ValidationError, frappe.DoesNotExistError):
			skipped.append({"slug": item.slug, "variant": item.variant})
	if cart.items or not cart.is_new():
		_save(cart)
	return cart, skipped


def attach_prescription(customer: str, prescription: str | None, line_group: str | None = None):
	cart = get_cart(customer, for_update=True)
	if not cart or not cart.items:
		frappe.throw(_("Your cart is empty"))
	if prescription:
		rx_policy.check_attachable(prescription, customer)
	for row in cart.items:
		if (not line_group or row.line_group == line_group) and row.eye != "N/A":
			row.prescription = prescription
	return _save(cart)


# ------------------------------------------------------------------ read model
def _quote_items(cart) -> list[dict]:
	return [
		{"key": r.name or str(i), "product": r.product, "product_variant": r.product_variant, "qty": r.qty}
		for i, r in enumerate(cart.items)
	]


def _variant_details(variants: list[str]) -> dict:
	if not variants:
		return {}
	rows = frappe.db.sql(
		f"""
		select v.name, v.sku, v.axis, v.base_curve, v.diameter, v.color,
			sph.value as sph, cyl.value as cyl, ad.value as `add`,
			p.slug, p.product_name, p.product_type, {catalog.PRIMARY_IMAGE_SQL} as image
		from `tabProduct Variant` v
		join `tabProduct` p on p.name = v.product
		left join `tabLens Power` sph on sph.name = v.sph
		left join `tabLens Power` cyl on cyl.name = v.cyl
		left join `tabLens Power` ad on ad.name = v.add_power
		where v.name in %(variants)s
		""",
		{"variants": tuple(variants)},
		as_dict=True,
	)
	return {r.name: r for r in rows}


def lens_params(d) -> dict:
	params = {
		"sph": d.sph,
		"cyl": d.cyl,
		"axis": cint(d.axis) or None,
		"add": d.get("add"),
		"bc": flt(d.base_curve) or None,
		"dia": flt(d.diameter) or None,
		"color": d.color or None,
	}
	return {k: (flt(v, 2) if isinstance(v, float) else v) for k, v in params.items() if v not in (None, "")}


def serialize(cart, q: "pricing.Quote | None" = None) -> dict:
	if not cart or not cart.items:
		empty = pricing.quote([])
		return {
			"id": cart.name if cart and not cart.is_new() else None,
			"lines": [],
			"count": 0,
			"requires_prescription": False,
			"totals": empty.as_dict(),
		}
	q = q or pricing.quote(_quote_items(cart), customer=cart.customer, coupon_code=cart.coupon)
	details = _variant_details([r.product_variant for r in cart.items])
	lines = []
	for row, line in zip(cart.items, q.lines, strict=True):
		d = details.get(row.product_variant) or frappe._dict()
		lines.append(
			{
				"id": row.name,
				"line_group": row.line_group,
				"eye": row.eye,
				"product": {
					"slug": d.slug,
					"name": d.product_name,
					"image": d.image,
					"requires_prescription": rx_policy.product_requires_rx(row.product),
				},
				"variant": row.product_variant,
				"sku": d.sku,
				"params": lens_params(d) if d.product_type == "Contact Lens" else {},
				"qty": cint(row.qty),
				"mrp": line.mrp,
				"unit_price": line.unit_price,
				"amount": line.gross,
				"prescription": row.prescription,
			}
		)
	totals = q.as_dict()
	if cart.flags.coupon_error and not totals["coupon_error"]:
		totals["coupon_error"] = cart.flags.coupon_error
	return {
		"id": cart.name,
		"lines": lines,
		"count": sum(cint(r.qty) for r in cart.items),
		"requires_prescription": any(line["product"]["requires_prescription"] for line in lines),
		"totals": totals,
	}


def count(customer: str) -> int:
	name = active_cart_name(customer)
	if not name:
		return 0
	return cint(
		frappe.db.sql(
			"select coalesce(sum(qty), 0) from `tabCart Item` where parent = %s and parenttype = 'Shopping Cart'",
			name,
		)[0][0]
	)
