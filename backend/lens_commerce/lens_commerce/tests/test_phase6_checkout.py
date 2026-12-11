"""Phase 6: pricing (GST split, coupons, shipping, COD), server cart, checkout and place_order."""

import threading

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, flt, today

from lens_commerce.api.v1 import account as account_api
from lens_commerce.exceptions import CouponError, EmptyCartError, OutOfStockError
from lens_commerce.services import allocation, checkout, pricing
from lens_commerce.services import cart as cart_service
from lens_commerce.services import order_state_machine as osm
from lens_commerce.tests import factories as f
from lens_commerce.tests.test_phase4_catalog import published_lens, variant_for

SETTINGS = "Lens Commerce Settings"
BASE_SETTINGS = {
	"seller_state": "Tamil Nadu",
	"free_shipping_threshold": 999,
	"default_shipping_charge": 99,
	"cod_enabled": 1,
	"cod_max_order_value": 10000,
	"cod_charge": 50,
	"rx_required_mode": "All Lens Orders",
	"min_shelf_life_days": 180,
}


def set_settings(**values):
	for key, value in values.items():
		frappe.db.set_single_value(SETTINGS, key, value)
	frappe.clear_document_cache(SETTINGS, SETTINGS)


def stock(variant, qty=10, supplier=None, expiry_days=400):
	return allocation.receive(
		variant,
		qty,
		supplier or f.make_supplier().name,
		"Main Warehouse",
		f.uid("LOT"),
		add_days(today(), -30),
		add_days(today(), expiry_days),
	)


def make_coupon(**kw):
	return frappe.get_doc(
		{
			"doctype": "Coupon",
			"code": f.uid("C")[:12],
			"discount_type": "Percentage",
			"discount_value": 10,
			"valid_from": add_days(today(), -1),
			"valid_to": add_days(today(), 30),
			"usage_limit_per_customer": 1,
			**kw,
		}
	).insert()


def approved_rx(customer):
	rx = frappe.get_doc(
		{
			"doctype": "Prescription",
			"customer": customer,
			"patient_name": "Test Patient",
			"prescription_type": "Contact Lens",
			"prescription_date": add_days(today(), -10),
			"od_sph": -2.0,
			"os_sph": -2.0,
		}
	).insert()
	frappe.db.set_value("Prescription", rx.name, "status", "Approved")
	return rx.name


def as_customer(customer):
	frappe.set_user(frappe.db.get_value("Customer Profile", customer, "user"))


class Phase6Case(IntegrationTestCase):
	def setUp(self):
		set_settings(**BASE_SETTINGS)
		self.brand = f.make_brand().name
		self.product = published_lens(self.brand, price=1000, mrp=1200, sph=(-3.0, -1.0))
		self.variant = variant_for(self.product.name, -2.0)
		self.customer = f.make_customer().name

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.clear_document_cache(SETTINGS, SETTINGS)

	def lens_item(self, qty=1, variant=None):
		return {
			"key": "1",
			"product": self.product.name,
			"product_variant": variant or self.variant,
			"qty": qty,
		}

	def add_pair(self, customer=None, qty=1, sph=-2.0):
		params = {"sph": sph, "bc": 8.6, "dia": 14.2}
		return cart_service.add_item(
			customer or self.customer,
			self.product.slug,
			right={"params": params, "qty": qty},
			left={"params": params, "qty": qty},
		)


# ---------------------------------------------------------------------- pricing
class TestPricing(Phase6Case):
	def test_gst_split_intra_state(self):
		q = pricing.quote([self.lens_item(qty=2)], place_of_supply_state="Tamil Nadu")
		# 2 x 1000 incl. 5% GST, above free shipping threshold
		self.assertEqual(q.subtotal, 2000)
		self.assertEqual(q.shipping_charge, 0)
		self.assertEqual(q.taxable_amount, flt(2000 / 1.05, 2))
		self.assertEqual(q.tax_amount, flt(2000 - flt(2000 / 1.05, 2), 2))
		self.assertEqual(q.igst_amount, 0)
		self.assertEqual(flt(q.cgst_amount + q.sgst_amount, 2), q.tax_amount)
		self.assertLessEqual(abs(q.cgst_amount - q.sgst_amount), 0.01)
		self.assertEqual(q.grand_total, 2000)

	def test_gst_split_inter_state(self):
		q = pricing.quote([self.lens_item(qty=2)], place_of_supply_state="Karnataka")
		self.assertEqual(q.cgst_amount, 0)
		self.assertEqual(q.sgst_amount, 0)
		self.assertEqual(q.igst_amount, q.tax_amount)
		self.assertGreater(q.igst_amount, 0)

	def test_no_split_without_place_of_supply(self):
		q = pricing.quote([self.lens_item()])
		self.assertGreater(q.tax_amount, 0)
		self.assertEqual(q.cgst_amount + q.sgst_amount + q.igst_amount, 0)

	def test_shipping_and_cod_taxed_with_goods(self):
		q = pricing.quote(
			[self.lens_item(qty=1, variant=None)],
			place_of_supply_state="Karnataka",
			payment_method="COD",
		)
		# 1000 < 999? no: 1000 >= 999 -> free shipping; COD 50 added
		self.assertEqual(q.shipping_charge, 0)
		self.assertEqual(q.cod_charge, 50)
		self.assertEqual(q.grand_total, 1050)
		self.assertEqual(q.taxable_amount, flt(flt(1000 / 1.05, 2) + flt(50 / 1.05, 2), 2))
		self.assertEqual(flt(q.taxable_amount + q.tax_amount, 2), q.grand_total)

	def test_shipping_below_threshold(self):
		set_settings(free_shipping_threshold=5000)
		q = pricing.quote([self.lens_item()])
		self.assertEqual(q.shipping_charge, 99)
		self.assertEqual(q.grand_total, 1099)

	def test_percentage_coupon_capped_and_spread(self):
		coupon = make_coupon(discount_value=20, max_discount_amount=150)
		items = [self.lens_item(qty=1), {**self.lens_item(qty=1), "key": "2"}]
		q = pricing.quote(items, customer=self.customer, coupon_code=coupon.name)
		self.assertEqual(q.discount_amount, 150)
		self.assertEqual(sum(line.discount_amount for line in q.lines), 150)
		self.assertEqual(q.grand_total, 1850)

	def test_fixed_and_free_shipping_coupons(self):
		set_settings(free_shipping_threshold=5000)
		fixed = make_coupon(discount_type="Fixed Amount", discount_value=200)
		q = pricing.quote([self.lens_item()], customer=self.customer, coupon_code=fixed.name)
		self.assertEqual(q.discount_amount, 200)
		self.assertEqual(q.grand_total, 800 + 99)
		free = make_coupon(discount_type="Free Shipping")
		q = pricing.quote([self.lens_item()], customer=self.customer, coupon_code=free.name)
		self.assertEqual(q.shipping_charge, 0)
		self.assertEqual(q.grand_total, 1000)

	def test_coupon_rules(self):
		minimum = make_coupon(min_order_value=5000)
		with self.assertRaises(CouponError):
			pricing.quote([self.lens_item()], customer=self.customer, coupon_code=minimum.name, strict=True)
		lenient = pricing.quote([self.lens_item()], customer=self.customer, coupon_code=minimum.name)
		self.assertIsNone(lenient.coupon)
		self.assertTrue(lenient.coupon_error)
		other_brand = make_coupon(applicable_brands=[{"brand": f.make_brand().name}])
		with self.assertRaises(CouponError):
			pricing.quote(
				[self.lens_item()], customer=self.customer, coupon_code=other_brand.name, strict=True
			)
		with self.assertRaises(CouponError):
			pricing.quote([self.lens_item()], customer=self.customer, coupon_code="NOPE-NOPE", strict=True)

	def test_cod_limit(self):
		set_settings(cod_max_order_value=500)
		with self.assertRaises(frappe.ValidationError):
			pricing.quote([self.lens_item()], payment_method="COD", strict=True)
		set_settings(cod_enabled=0)
		self.assertFalse(pricing.quote([self.lens_item()]).cod_available)


# ---------------------------------------------------------------------- cart
class TestCart(Phase6Case):
	def setUp(self):
		super().setUp()
		stock(self.variant, 20)

	def test_add_pair_and_merge_same_power(self):
		cart = self.add_pair()
		self.assertEqual(len(cart.items), 2)
		self.assertEqual({r.eye for r in cart.items}, {"Right", "Left"})
		self.assertEqual(cart.items[0].line_group, cart.items[1].line_group)
		cart = self.add_pair(qty=2)
		self.assertEqual(len(cart.items), 2)
		self.assertEqual([r.qty for r in cart.items], [3, 3])
		data = cart_service.serialize(cart)
		self.assertEqual(data["count"], 6)
		self.assertEqual(data["totals"]["subtotal"], 6000)
		self.assertTrue(data["requires_prescription"])
		self.assertEqual(data["lines"][0]["params"]["sph"], -2.0)

	def test_update_remove_and_one_active_cart(self):
		cart = self.add_pair()
		cart = cart_service.update_item(self.customer, cart.items[0].name, 5)
		self.assertEqual(cart.items[0].qty, 5)
		with self.assertRaises(frappe.ValidationError):
			cart_service.update_item(self.customer, cart.items[0].name, 21)
		cart = cart_service.remove_item(self.customer, line_group=cart.items[0].line_group)
		self.assertEqual(len(cart.items), 0)
		self.assertEqual(frappe.db.count("Shopping Cart", {"customer": self.customer, "status": "Active"}), 1)

	def test_out_of_stock_power_rejected(self):
		with self.assertRaises(OutOfStockError):
			self.add_pair(sph=-1.0)

	def test_coupon_apply_strict(self):
		self.add_pair()
		with self.assertRaises(CouponError):
			cart_service.apply_coupon(self.customer, "NOPE-NOPE")
		coupon = make_coupon()
		cart = cart_service.apply_coupon(self.customer, coupon.name.lower())
		self.assertEqual(cart.coupon, coupon.name)
		self.assertEqual(cart.discount_amount, 200)

	def test_merge_guest_cart_skips_bad_lines(self):
		cart, skipped = cart_service.merge_guest_cart(
			self.customer,
			[
				{"slug": self.product.slug, "variant": self.variant, "eye": "Right", "qty": 2},
				{"slug": self.product.slug, "variant": "VAR-NOPE", "eye": "Left", "qty": 1},
				{"slug": self.product.slug, "variant": self.variant, "eye": "N/A", "qty": 1},
			],
		)
		self.assertEqual(len(cart.items), 1)
		self.assertEqual(cart.items[0].qty, 2)
		self.assertEqual(len(skipped), 2)

	def test_attach_prescription_ownership(self):
		self.add_pair()
		other_rx = approved_rx(f.make_customer().name)
		with self.assertRaises(frappe.DoesNotExistError):
			cart_service.attach_prescription(self.customer, other_rx)
		rx = approved_rx(self.customer)
		cart = cart_service.attach_prescription(self.customer, rx)
		self.assertTrue(all(r.prescription == rx for r in cart.items))


# ---------------------------------------------------------------------- addresses
class TestAddresses(Phase6Case):
	def test_address_crud_scoped_to_customer(self):
		other = f.make_customer().name
		as_customer(self.customer)
		data = dict(
			full_name="Asha",
			phone="9876543210",
			address_line1="1 MG Road",
			city="Bengaluru",
			state="Karnataka",
			pincode="560001",
		)
		first = account_api.add_address(**data)["data"]
		self.assertTrue(first["is_default"])
		second = account_api.add_address(**{**data, "label": "Work"})["data"]
		self.assertFalse(second["is_default"])
		account_api.set_default_address(second["id"])
		self.assertEqual(
			frappe.db.get_value("Customer Profile", self.customer, "default_shipping_address"), second["id"]
		)
		account_api.delete_address(second["id"])
		rows = account_api.list_addresses()["data"]
		self.assertEqual([r["id"] for r in rows], [first["id"]])
		self.assertTrue(rows[0]["is_default"])

		as_customer(other)
		with self.assertRaises(frappe.DoesNotExistError):
			account_api.update_address(first["id"], city="Mysuru")


# ---------------------------------------------------------------------- place order
class TestPlaceOrder(Phase6Case):
	def setUp(self):
		super().setUp()
		self.batch = stock(self.variant, 10)
		self.address = f.make_address(self.customer).name  # Tamil Nadu

	def place(self, key=None, **kw):
		return checkout.place_order(
			self.customer,
			shipping_address=kw.pop("shipping_address", self.address),
			payment_method=kw.pop("payment_method", "COD"),
			idempotency_key=key or frappe.generate_hash(length=16),
			**kw,
		)

	def test_cod_order_end_to_end(self):
		self.add_pair(qty=2)
		order, created = self.place()
		self.assertTrue(created)
		so = frappe.get_doc("Sales Order", order)
		self.assertEqual(so.docstatus, 1)
		self.assertEqual(so.status, "Prescription Pending")  # All Lens Orders, no Rx
		self.assertEqual(so.payment_status, "Pending")
		self.assertTrue(so.prescription_required)
		self.assertEqual(so.subtotal, 4000)
		self.assertEqual(so.cod_charge, 50)
		self.assertEqual(so.grand_total, 4050)
		self.assertEqual(so.igst_amount, 0)
		self.assertEqual(flt(so.cgst_amount + so.sgst_amount, 2), flt(so.grand_total - so.taxable_amount, 2))
		self.assertIn("Chennai", so.shipping_address_snapshot)
		self.assertEqual({r.item_status for r in so.items}, {"Reserved"})

		batch = frappe.get_doc("Stock Batch", self.batch)
		self.assertEqual((batch.available_qty, batch.reserved_qty), (6, 4))
		inv = frappe.db.get_value(
			"Inventory",
			{"product_variant": self.variant, "warehouse": "Main Warehouse"},
			["available_qty", "reserved_qty"],
		)
		self.assertEqual(tuple(inv), (6, 4))
		self.assertEqual(
			frappe.db.count("Stock Movement", {"reference_name": order, "movement_type": "Reservation"}), 2
		)
		payment = frappe.get_doc("Payment Record", {"sales_order": order})
		self.assertEqual((payment.docstatus, payment.status, payment.amount), (1, "Pending", 4050))
		self.assertEqual(
			frappe.db.get_value("Shopping Cart", {"converted_order": order}, "status"), "Converted"
		)
		self.assertEqual(
			frappe.get_all("Order Status History", {"sales_order": order}, pluck="to_status"),
			["Prescription Pending"],
		)

	def test_idempotent_retry_returns_same_order(self):
		self.add_pair()
		order, created = self.place(key="retry-key-0001")
		again, created_again = self.place(key="retry-key-0001")
		self.assertEqual((order, created, created_again), (again, True, False))
		self.assertEqual(frappe.db.count("Sales Order", {"customer": self.customer}), 1)
		# another customer may reuse the same client key: keys are customer-scoped
		other = f.make_customer().name
		self.add_pair(customer=other)
		other_order, other_created = checkout.place_order(
			other, f.make_address(other).name, "COD", "retry-key-0001"
		)
		self.assertTrue(other_created)
		self.assertNotEqual(other_order, order)

	def test_empty_cart(self):
		with self.assertRaises(EmptyCartError):
			self.place()

	def test_approved_rx_goes_to_processing(self):
		self.add_pair()
		order, _ = self.place(prescription=approved_rx(self.customer))
		self.assertEqual(frappe.db.get_value("Sales Order", order, "status"), "Processing")

	def test_rx_optional_mode(self):
		set_settings(rx_required_mode="Optional")
		self.add_pair()
		order, _ = self.place()
		so = frappe.get_doc("Sales Order", order)
		self.assertEqual((so.status, so.prescription_required), ("Processing", 0))

	def test_inter_state_igst_and_coupon_usage(self):
		coupon = make_coupon(discount_value=10)
		self.add_pair()
		cart_service.apply_coupon(self.customer, coupon.name)
		ka = f.make_address(self.customer, state="Karnataka", city="Bengaluru", pincode="560001").name
		order, _ = self.place(shipping_address=ka)
		so = frappe.get_doc("Sales Order", order)
		self.assertEqual(so.discount_amount, 200)
		self.assertEqual(so.cgst_amount + so.sgst_amount, 0)
		self.assertGreater(so.igst_amount, 0)
		self.assertEqual(so.place_of_supply_state, "Karnataka")
		self.assertEqual(frappe.db.get_value("Coupon", coupon.name, "used_count"), 1)
		# per-customer limit 1: a second order cannot use it
		self.add_pair()
		with self.assertRaises(CouponError):
			cart_service.apply_coupon(self.customer, coupon.name)

	def test_foreign_address_rejected(self):
		self.add_pair()
		other_address = f.make_address(f.make_customer().name).name
		with self.assertRaises(frappe.DoesNotExistError):
			self.place(shipping_address=other_address)

	def test_prepaid_not_available_yet(self):
		self.add_pair()
		with self.assertRaises(frappe.ValidationError):
			self.place(payment_method="Prepaid")

	def test_oversell_rolls_back(self):
		set_settings(cod_max_order_value=0)
		cart = self.add_pair(qty=5)
		cart_service.update_item(self.customer, cart.items[0].name, 6)  # 11 > 10 in stock
		frappe.db.savepoint("before_order")
		with self.assertRaises(OutOfStockError):
			self.place()
		frappe.db.rollback(save_point="before_order")
		self.assertEqual(frappe.db.get_value("Stock Batch", self.batch, "available_qty"), 10)

	def test_supplier_covers_shortfall(self):
		set_settings(cod_max_order_value=0)
		supplier = f.make_supplier().name
		frappe.get_doc(
			{
				"doctype": "Supplier Product",
				"supplier": supplier,
				"product": self.product.name,
				"cost_price": 600,
				"availability_status": "In Stock",
			}
		).insert()
		cart = self.add_pair(qty=5)
		cart_service.update_item(self.customer, cart.items[0].name, 8)  # 13 > 10 own stock
		order, _ = self.place()
		so = frappe.get_doc("Sales Order", order)
		self.assertEqual(frappe.db.get_value("Stock Batch", self.batch, "available_qty"), 0)
		self.assertIn("Pending", {r.item_status for r in so.items})

	def test_cancel_releases_stock(self):
		self.add_pair(qty=2)
		order, _ = self.place()
		osm.transition(order, "Cancelled", source="Customer", reason="Changed my mind")
		batch = frappe.get_doc("Stock Batch", self.batch)
		self.assertEqual((batch.available_qty, batch.reserved_qty), (10, 0))
		self.assertEqual(frappe.db.get_value("Payment Record", {"sales_order": order}, "status"), "Cancelled")
		from lens_commerce.exceptions import InvalidTransitionError

		with self.assertRaises(InvalidTransitionError):
			osm.transition(order, "Processing")

	def test_client_prices_ignored(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1)
		so.items[0].unit_price = 1
		so.grand_total = 1
		so.save()
		self.assertEqual(so.items[0].unit_price, 1000)
		self.assertEqual(so.grand_total, 1050)  # COD charge, free shipping


# ---------------------------------------------------------------------- concurrency
class TestConcurrentPlaceOrder(IntegrationTestCase):
	"""Real concurrency: each worker thread has its own DB connection and commits.

	Data is committed so other connections can see it, then deleted in tearDown.
	"""

	def setUp(self):
		set_settings(**BASE_SETTINGS)
		self.brand = f.make_brand().name
		self.product = published_lens(self.brand, price=1000, mrp=1200, sph=(-2.0, -2.0))
		self.variant = variant_for(self.product.name, -2.0)
		self.batch = stock(self.variant, 1)
		self.customers = [f.make_customer().name for _ in range(2)]
		self.addresses = [f.make_address(c).name for c in self.customers]
		frappe.db.commit()

	def tearDown(self):
		frappe.db.rollback()
		frappe.set_user("Administrator")
		_purge(self.customers, self.product.name, self.brand)
		frappe.db.commit()
		frappe.clear_document_cache(SETTINGS, SETTINGS)

	def _run(self, jobs):
		site, sites_path = frappe.local.site, frappe.local.sites_path
		barrier = threading.Barrier(len(jobs))
		results = [None] * len(jobs)

		def worker(i, customer, address, key):
			frappe.init(site=site, sites_path=sites_path)
			frappe.connect()
			try:
				frappe.set_user(frappe.db.get_value("Customer Profile", customer, "user"))
				barrier.wait(timeout=10)
				name, created = checkout.place_order(customer, address, "COD", key)
				frappe.db.commit()
				results[i] = ("ok", name, created)
			except Exception as e:
				frappe.db.rollback()
				results[i] = ("error", type(e).__name__, str(e))
			finally:
				frappe.destroy()

		threads = [threading.Thread(target=worker, args=(i, *job)) for i, job in enumerate(jobs)]
		for t in threads:
			t.start()
		for t in threads:
			t.join(timeout=60)
		return results

	def _fill_cart(self, customer, qty=1):
		cart_service.add_item(
			customer,
			self.product.slug,
			right={"params": {"sph": -2.0, "bc": 8.6, "dia": 14.2}, "qty": qty},
		)

	def test_no_oversell_across_customers(self):
		for c in self.customers:
			self._fill_cart(c)
		frappe.db.commit()
		results = self._run(
			[
				(c, a, frappe.generate_hash(length=16))
				for c, a in zip(self.customers, self.addresses, strict=True)
			]
		)
		ok = [r for r in results if r and r[0] == "ok"]
		failed = [r for r in results if r and r[0] == "error"]
		self.assertEqual(len(ok), 1, results)
		self.assertEqual(len(failed), 1, results)
		self.assertEqual(failed[0][1], "OutOfStockError", results)
		batch = frappe.db.get_value("Stock Batch", self.batch, ["available_qty", "reserved_qty"])
		self.assertEqual(tuple(batch), (0, 1))
		self.assertEqual(frappe.db.count("Sales Order", {"customer": ("in", self.customers)}), 1)

	def test_double_submit_creates_one_order(self):
		customer, address = self.customers[0], self.addresses[0]
		self._fill_cart(customer)
		frappe.db.commit()
		results = self._run(
			[(customer, address, "double-click-key"), (customer, address, "double-click-key")]
		)
		self.assertTrue(all(r and r[0] == "ok" for r in results), results)
		self.assertEqual(results[0][1], results[1][1])
		self.assertEqual(sorted(r[2] for r in results), [False, True])
		self.assertEqual(frappe.db.count("Sales Order", {"customer": customer}), 1)
		self.assertEqual(frappe.db.count("Payment Record", {"customer": customer}), 1)

	def test_parallel_different_keys_same_cart(self):
		customer, address = self.customers[0], self.addresses[0]
		self._fill_cart(customer)
		frappe.db.commit()
		results = self._run([(customer, address, "tab-one-key-01"), (customer, address, "tab-two-key-02")])
		ok = [r for r in results if r[0] == "ok"]
		self.assertEqual(len(ok), 1, results)
		self.assertEqual([r[1] for r in results if r[0] == "error"], ["EmptyCartError"], results)
		self.assertEqual(frappe.db.count("Sales Order", {"customer": customer}), 1)


def _purge(customers: list[str], product: str, brand: str):
	"""Hard-delete committed test data, ledgers included (bypasses controllers on purpose)."""
	orders = frappe.get_all("Sales Order", {"customer": ("in", customers)}, pluck="name")
	variants = frappe.get_all("Product Variant", {"product": product}, pluck="name")
	batches = (
		frappe.get_all("Stock Batch", {"product_variant": ("in", variants)}, pluck="name") if variants else []
	)
	carts = frappe.get_all("Shopping Cart", {"customer": ("in", customers)}, pluck="name")
	users = frappe.get_all("Customer Profile", {"name": ("in", customers)}, pluck="user")
	suppliers = frappe.get_all("Stock Batch", {"name": ("in", batches)}, pluck="supplier") if batches else []
	spec = frappe.get_all("Lens Specification", {"product": product}, pluck="name")

	def delete(doctype, filters):
		frappe.db.delete(doctype, filters)

	if orders:
		delete("Sales Order Item", {"parent": ("in", orders)})
		delete("Order Status History", {"sales_order": ("in", orders)})
		delete("Payment Record", {"sales_order": ("in", orders)})
		delete("Audit Log", {"reference_name": ("in", orders)})
		delete("Sales Order", {"name": ("in", orders)})
	if carts:
		delete("Cart Item", {"parent": ("in", carts)})
		delete("Shopping Cart", {"name": ("in", carts)})
	if variants:
		delete("Stock Movement", {"product_variant": ("in", variants)})
		delete("Inventory", {"product_variant": ("in", variants)})
		delete("Stock Batch", {"product_variant": ("in", variants)})
		delete("Product Variant", {"name": ("in", variants)})
	if spec:
		delete("Lens Parameter Option", {"parent": ("in", spec)})
		delete("Lens Specification", {"name": ("in", spec)})
	delete("Product Image", {"parent": product})
	delete("Product", {"name": product})
	delete("Brand", {"name": brand})
	delete("Customer Address", {"customer": ("in", customers)})
	delete("Customer Profile", {"name": ("in", customers)})
	if users:
		delete("Has Role", {"parent": ("in", users)})
		delete("User", {"name": ("in", users)})
	if suppliers:
		delete("Supplier", {"name": ("in", suppliers)})
