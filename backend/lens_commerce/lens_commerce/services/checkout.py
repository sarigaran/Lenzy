"""Checkout: pincode check, order summary and place_order.

place_order is idempotent and safe under concurrency:
- the customer's Active cart row is locked first, so two submits from the same customer serialise;
  the loser finds the cart converted and gets the winner's order back for the same idempotency key;
- Sales Order.idempotency_key is UNIQUE (customer-scoped hash), a backstop for any other race;
- the coupon row is locked while its usage limits are re-checked;
- stock is reserved from FEFO batches locked with SELECT ... FOR UPDATE, so two customers can never
  reserve the same unit. A line that own stock cannot cover must have an eligible supplier,
  otherwise the whole order rolls back with OutOfStockError.
"""

import re

import frappe
from frappe import _
from frappe.utils import cint, now_datetime
from frappe.utils.data import sha256_hash

from lens_commerce.exceptions import EmptyCartError, OutOfStockError
from lens_commerce.services import allocation, catalog, pricing, rx_policy, rx_verification
from lens_commerce.services import cart as cart_service
from lens_commerce.utils.india import is_valid_pincode

_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_NOTES = 500


# ------------------------------------------------------------------ helpers
def _settings():
	return frappe.get_cached_doc("Lens Commerce Settings")


def _address(customer: str, address: str | None, purpose: str) -> frappe._dict:
	if not address:
		frappe.throw(_("Choose a {0} address").format(purpose))
	row = frappe.db.get_value(
		"Customer Address",
		address,
		["name", "customer", "is_deleted", "address_type", "state", "pincode"],
		as_dict=True,
	)
	if not row or row.customer != customer or row.is_deleted:
		frappe.throw(_("Address not found"), frappe.DoesNotExistError)
	if purpose == "delivery" and row.address_type == "Billing":
		frappe.throw(_("This address is saved for billing only"))
	return row


def delivery_estimate(variants: list[str]) -> int | None:
	etas = [catalog.variant_offer(v)["eta_days"] for v in set(variants)]
	if not etas or any(e is None for e in etas):
		return None
	return max(etas)


def idempotency_hash(customer: str, key: str) -> str:
	if not key or not _IDEMPOTENCY_RE.match(key):
		frappe.throw(_("Invalid request. Please refresh the page and try again."))
	return sha256_hash(f"{customer}:{key}")[:40]


# ------------------------------------------------------------------ pincode
def check_pincode(pincode: str) -> dict:
	pincode = (pincode or "").strip()
	if not is_valid_pincode(pincode):
		frappe.throw(_("Enter a valid 6-digit pincode"))
	s = _settings()
	# No courier integration yet: every valid Indian pincode is serviceable (Phase 11 adds carriers).
	return {
		"pincode": pincode,
		"serviceable": True,
		"cod_available": bool(cint(s.cod_enabled)),
		"cod_max_order_value": s.cod_max_order_value,
		"eta_days": catalog.OWN_STOCK_DELIVERY_DAYS,
	}


# ------------------------------------------------------------------ summary
def get_summary(
	customer: str,
	shipping_address: str | None = None,
	payment_method: str | None = None,
	prescription: str | None = None,
) -> dict:
	cart = cart_service.get_cart(customer)
	if not cart or not cart.items:
		frappe.throw(_("Your cart is empty"), EmptyCartError)
	pos = _address(customer, shipping_address, "delivery").state if shipping_address else None
	q = pricing.quote(
		cart_service._quote_items(cart),
		customer=customer,
		coupon_code=cart.coupon,
		place_of_supply_state=pos,
		payment_method=payment_method if payment_method == "COD" else None,
	)
	rx_required = any(rx_policy.product_requires_rx(r.product) for r in cart.items)
	rx_satisfied = not rx_required or all(
		rx_policy.is_usable(r.prescription or prescription, customer)
		for r in cart.items
		if rx_policy.product_requires_rx(r.product)
	)
	out = cart_service.serialize(cart, q)
	out["prescription"] = {
		"required": rx_required,
		"satisfied": rx_satisfied,
		"mode": _settings().rx_required_mode,
		"options": rx_policy.list_usable(customer) if rx_required else [],
	}
	out["payment_methods"] = [
		{
			"id": "COD",
			"label": "Cash on delivery",
			"available": q.cod_available,
			"reason": q.cod_unavailable_reason,
			"charge": pricing._settings().cod_charge if q.cod_available else 0,
		}
	]
	out["eta_days"] = delivery_estimate([r.product_variant for r in cart.items])
	return out


# ------------------------------------------------------------------ place order
def _existing_order(key_hash: str, lock: bool = False) -> str | None:
	"""Plain read first (a locking read on a missing unique key takes an InnoDB gap lock, and two
	gap locks followed by two inserts deadlock). After the cart lock, `lock=True` reads the latest
	committed row instead of this transaction's snapshot."""
	suffix = " for update" if lock else ""
	row = frappe.db.sql(f"select name from `tabSales Order` where idempotency_key = %s{suffix}", key_hash)
	return row[0][0] if row else None


MAX_ATTEMPTS = 3


def place_order(customer: str, *args, **kwargs) -> tuple[str, bool]:
	"""Retry on lock conflicts. MariaDB raises 1213 (deadlock) or 1020 (snapshot isolation: the row
	changed after this transaction's snapshot) when a concurrent order won a lock; a fresh
	transaction then sees the winner's commit and resolves cleanly (same order back for the same
	key, EmptyCartError, or OutOfStockError)."""
	for attempt in range(1, MAX_ATTEMPTS + 1):
		try:
			return _place_order(customer, *args, **kwargs)
		except frappe.QueryDeadlockError:
			frappe.db.rollback()
			if attempt == MAX_ATTEMPTS:
				frappe.throw(_("We could not place your order right now. Please try again."))


def _place_order(
	customer: str,
	shipping_address: str,
	payment_method: str,
	idempotency_key: str,
	billing_address: str | None = None,
	prescription: str | None = None,
	customer_notes: str | None = None,
) -> tuple[str, bool]:
	"""Returns (order name, created). created=False when the key was already used."""
	key_hash = idempotency_hash(customer, idempotency_key)
	existing = _existing_order(key_hash)
	if existing:
		return existing, False

	pricing.validate_payment_method(payment_method)
	ship = _address(customer, shipping_address, "delivery")
	bill = _address(customer, billing_address, "billing") if billing_address else ship
	if prescription:
		rx_policy.check_attachable(prescription, customer)
	notes = (customer_notes or "").strip()[:MAX_NOTES] or None

	# 1. serialise per customer on the cart row
	cart = cart_service.get_cart(customer, for_update=True)
	if not cart or not cart.items:
		existing = _existing_order(key_hash, lock=True)
		if existing:  # a concurrent request with the same key won
			return existing, False
		frappe.throw(_("Your cart is empty"), EmptyCartError)

	# 2. lock the coupon while usage limits are re-checked by the strict quote in validate()
	if cart.coupon:
		frappe.db.sql("select name from `tabCoupon` where name = %s for update", cart.coupon)

	rx_lines = []
	items = []
	for row in cart.items:
		line_rx = row.prescription or (prescription if row.eye != "N/A" else None)
		if rx_policy.product_requires_rx(row.product):
			rx_lines.append(line_rx)
		items.append(
			{
				"product": row.product,
				"product_variant": row.product_variant,
				"qty": row.qty,
				"eye": row.eye,
				"line_group": row.line_group,
				"prescription": line_rx,
			}
		)

	so = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"customer": customer,
			"order_date": now_datetime(),
			"source": "Web",
			"payment_method": payment_method,
			"shipping_address": ship.name,
			"billing_address": bill.name,
			"coupon": cart.coupon,
			"prescription": prescription,
			"prescription_required": 1 if rx_lines else 0,
			"idempotency_key": key_hash,
			"customer_notes": notes,
			"items": items,
		}
	)
	so.flags.strict_pricing = True
	so.flags.ignore_permissions = True
	try:
		so.insert()
		so.submit()
	except frappe.UniqueValidationError:
		frappe.db.rollback()
		existing = _existing_order(key_hash, lock=True)
		if existing:
			return existing, False
		raise

	# 3. reserve stock, variants in a fixed order to avoid lock-order deadlocks
	for row in sorted(so.items, key=lambda r: (r.product_variant, r.idx)):
		reserved = allocation.reserve(row.product_variant, row.qty, "Sales Order", so.name, row.name)
		reserved_qty = sum(r.qty for r in reserved)
		if reserved_qty < cint(row.qty) and not allocation.supplier_can_fulfil(row.product_variant):
			frappe.throw(
				_("{0} is out of stock in the power you chose. Please update your cart.").format(
					frappe.get_cached_value("Product", row.product, "product_name")
				),
				OutOfStockError,
			)
		if reserved_qty == cint(row.qty):
			frappe.db.set_value("Sales Order Item", row.name, "item_status", "Reserved")

	# 4. coupon usage counter (limits were enforced by the strict quote under the coupon lock)
	if so.coupon:
		frappe.db.set_value("Coupon", so.coupon, "used_count", pricing.coupon_usage(so.coupon))

	# 5. payment
	if payment_method == "COD":
		payment = frappe.get_doc(
			{
				"doctype": "Payment Record",
				"sales_order": so.name,
				"customer": customer,
				"amount": so.grand_total,
				"payment_method": "COD",
				"gateway": "Manual",
				"idempotency_key": key_hash,
			}
		)
		payment.flags.ignore_permissions = True
		payment.insert()
		payment.submit()
		frappe.db.set_value("Sales Order", so.name, "payment_status", "Pending")

	# 6. status: queue attached prescriptions for verification (unless approved and matching);
	# then Processing, Prescription Under Review or Prescription Pending (COD needs no capture)
	for rx in sorted({rx for rx in rx_lines if rx}):
		rx_verification.request(rx, so.name)
	rx_verification.sync_order(so.name, source="Customer", reason="Order placed")

	# 7. close the cart
	frappe.db.set_value(
		"Shopping Cart", cart.name, {"status": "Converted", "converted_order": so.name}, update_modified=True
	)
	return so.name, True
