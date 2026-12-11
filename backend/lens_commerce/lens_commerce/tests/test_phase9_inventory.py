"""Phase 9: FEFO allocation guards, receiving, adjustments, expiry job, inventory rebuild, ledger invariant."""

import random
from unittest.mock import patch

import frappe
from frappe.utils import add_days, cint, today

from lens_commerce.api.v1 import admin as admin_api
from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import allocation, inventory, purchasing
from lens_commerce.tests import factories as f
from lens_commerce.tests.test_phase3_auth_permissions import make_staff
from lens_commerce.tests.test_phase4_catalog import variant_for
from lens_commerce.tests.test_phase6_checkout import Phase6Case, set_settings
from lens_commerce.tests.test_phase8_purchasing import listing

WH = "Main Warehouse"


def batch(variant, qty=10, expiry_days=400, warehouse=WH, supplier=None, mfg_days=-30, lot=None):
	return allocation.receive(
		variant,
		qty,
		supplier or f.make_supplier().name,
		warehouse,
		lot or f.uid("LOT"),
		add_days(today(), mfg_days),
		add_days(today(), expiry_days),
	)


def warehouse(**kw):
	return (
		frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": f.uid("WH"),
				"warehouse_type": "Business",
				"is_active": 1,
				"is_sellable": 1,
				**kw,
			}
		)
		.insert()
		.name
	)


def buckets(name):
	return frappe.db.get_value(
		"Stock Batch",
		name,
		["available_qty", "reserved_qty", "sold_qty", "expired_qty", "damaged_qty", "received_qty"],
		as_dict=True,
	)


class Phase9Case(Phase6Case):
	def setUp(self):
		super().setUp()
		self.supplier = f.make_supplier().name
		self.order = f.make_sales_order(customer=self.customer, variant=self.variant, qty=4)
		self.row = self.order.items[0].name

	def reserve(self, qty, variant=None):
		return allocation.reserve(variant or self.variant, qty, "Sales Order", self.order.name, self.row)

	def assert_ledger_ok(self):
		self.assertEqual(inventory.check_ledger(), [])
		self.assertEqual(inventory.rebuild_inventory(), 0)


# ---------------------------------------------------------------------- allocation guards
class TestAllocationGuards(Phase9Case):
	def test_expired_short_dated_and_unsellable_never_allocated(self):
		expired = batch(self.variant, expiry_days=-1, mfg_days=-400)
		short = batch(self.variant, expiry_days=100)  # min shelf life is 180 days
		quarantine = batch(self.variant, warehouse="Quarantine")
		closed = batch(self.variant, warehouse=warehouse(is_active=0))
		self.assertEqual(self.reserve(4), [])
		for b in (expired, short, quarantine, closed):
			self.assertEqual(buckets(b).reserved_qty, 0)

	def test_fefo_order_and_partial(self):
		late = batch(self.variant, qty=5, expiry_days=700)
		early = batch(self.variant, qty=2, expiry_days=300)
		got = self.reserve(4)
		self.assertEqual([(r.stock_batch, r.qty) for r in got], [(early, 2), (late, 2)])
		self.assertEqual(sum(r.qty for r in self.reserve(10)), 3)  # only 3 left
		self.assert_ledger_ok()


# ---------------------------------------------------------------------- receiving
class TestReceiving(Phase9Case):
	def setUp(self):
		super().setUp()
		self.mails = []
		mailer = patch.object(purchasing, "_send", side_effect=lambda **kw: self.mails.append(kw))
		mailer.start()
		self.addCleanup(mailer.stop)

	def replenishment_po(self, qty=10):
		po = frappe.get_doc(
			{
				"doctype": "Purchase Order",
				"supplier": self.supplier,
				"po_type": "Stock Replenishment",
				"order_date": today(),
				"ship_to_type": "Warehouse",
				"ship_to_warehouse": WH,
				"items": [{"product_variant": self.variant, "qty": qty, "unit_cost": 350}],
			}
		)
		po.insert()
		po.submit()
		return po

	def test_replenishment_partial_then_same_lot_tops_up(self):
		po = self.replenishment_po(10)
		row = po.items[0].name
		line = {
			"item": row,
			"batch_no": "lot-9",
			"manufacturing_date": add_days(today(), -10),
			"expiry_date": add_days(today(), 600),
		}
		out = inventory.receive_purchase_order(po.name, [{**line, "qty": 4}])
		self.assertEqual(out["status"], "Partially Received")
		again = inventory.receive_purchase_order(po.name, [{**line, "qty": 5, "damaged_qty": 1}])
		self.assertEqual(again, {"status": "Received", "batches": out["batches"]})
		b = buckets(out["batches"][0])
		self.assertEqual((b.received_qty, b.available_qty, b.damaged_qty), (10, 9, 1))
		self.assertEqual(frappe.db.get_value("Stock Batch", out["batches"][0], "batch_no"), "LOT-9")
		with self.assertRaises(InvalidTransitionError):
			inventory.receive_purchase_order(po.name, [{**line, "qty": 1}])
		self.assert_ledger_ok()

	def test_short_dated_and_over_receipt_refused(self):
		po = self.replenishment_po(3)
		line = {"item": po.items[0].name, "batch_no": "L1", "manufacturing_date": add_days(today(), -10)}
		with self.assertRaises(inventory.StockError):
			inventory.receive_purchase_order(
				po.name, [{**line, "qty": 3, "expiry_date": add_days(today(), 90)}]
			)
		with self.assertRaises(frappe.ValidationError):
			inventory.receive_purchase_order(
				po.name, [{**line, "qty": 4, "expiry_date": add_days(today(), 600)}]
			)

	def test_back_to_back_goods_reserved_for_their_order(self):
		set_settings(rx_required_mode="Optional", allow_direct_supplier_shipping=0)
		listing(self.supplier, self.product.name, self.variant, cost=380)
		from lens_commerce.services import checkout

		self.add_pair(qty=1)
		order, _ = checkout.place_order(
			self.customer,
			shipping_address=f.make_address(self.customer).name,
			payment_method="COD",
			idempotency_key=frappe.generate_hash(length=16),
		)
		purchasing.create_supplier_orders(order)
		po = frappe.get_doc("Purchase Order", {"sales_order": order})
		self.assertEqual(po.po_type, "Back-to-Back")
		purchasing.confirm(po.name)
		lines = [
			{
				"item": r.name,
				"qty": r.qty,
				"batch_no": "B2B-1",
				"manufacturing_date": add_days(today(), -5),
				"expiry_date": add_days(today(), 500),
			}
			for r in po.items
		]
		ship = purchasing.add_dispatch(po.name, "DTDC", "D123", lines, "b2b-dispatch-1")["shipment"]
		out = inventory.receive_purchase_order(
			po.name, [{"item": ln["item"], "qty": ln["qty"]} for ln in lines]
		)
		self.assertEqual(out["status"], "Received")
		[b] = set(out["batches"])
		self.assertEqual((buckets(b).reserved_qty, buckets(b).available_qty), (2, 0))
		self.assertEqual(
			set(frappe.get_all("Sales Order Item", {"parent": order}, pluck="item_status")), {"Reserved"}
		)
		self.assertEqual(frappe.db.get_value("Fulfilment", po.fulfilment, "status"), "Received at Warehouse")
		self.assertEqual(frappe.db.get_value("Shipment", ship, "status"), "Delivered")
		with self.assertRaises(InvalidTransitionError):  # drop ship POs are never received here
			frappe.db.set_value("Purchase Order", po.name, "po_type", "Drop Ship")
			inventory.receive_purchase_order(po.name, [{"item": po.items[0].name, "qty": 1}])
		self.assert_ledger_ok()


# ---------------------------------------------------------------------- adjustments
class TestAdjustments(Phase9Case):
	def test_gain_loss_damage(self):
		b = batch(self.variant, qty=10)
		inventory.adjust(b, "Count Gain", 2, "Found in recount")
		inventory.adjust(b, "Count Loss", 3, "Missing in recount")
		inventory.adjust(b, "Damage", 1, "Crushed box")
		got = buckets(b)
		self.assertEqual((got.received_qty, got.available_qty, got.damaged_qty), (9, 8, 1))
		with self.assertRaises(frappe.ValidationError):
			inventory.adjust(b, "Count Loss", 50, "Too many")
		with self.assertRaises(frappe.ValidationError):
			inventory.adjust(b, "Damage", 1, "")  # reason required
		self.assertEqual(
			frappe.db.count("Stock Movement", {"stock_batch": b, "movement_type": "Adjustment"}), 2
		)
		self.assert_ledger_ok()

	def test_only_inventory_roles(self):
		b = batch(self.variant)
		frappe.set_user(make_staff("Support Agent"))
		with self.assertRaises(frappe.PermissionError):
			admin_api.adjust_stock(b, "Damage", 1, "test")
		frappe.set_user(make_staff("Inventory Manager"))
		self.assertEqual(admin_api.adjust_stock(b, "Damage", 1, "Dropped")["data"].damaged_qty, 1)

	def test_direct_quantity_edits_blocked(self):
		b = frappe.get_doc("Stock Batch", batch(self.variant))
		b.available_qty = 99
		with self.assertRaises(frappe.ValidationError):
			b.save()


# ---------------------------------------------------------------------- expiry
class TestExpiry(Phase9Case):
	def test_expired_reservation_moves_to_valid_stock_and_rest_written_off(self):
		old = batch(self.variant, qty=5, expiry_days=300)
		self.reserve(3)
		fresh = batch(self.variant, qty=5, expiry_days=700)
		frappe.db.set_value("Stock Batch", old, "expiry_date", add_days(today(), -1))
		stats = inventory.expire_batches()
		self.assertEqual((stats["moved"], stats["written_off"], stats["unresolved"]), (3, 5, 0))
		self.assertEqual(
			(buckets(old).reserved_qty, buckets(old).expired_qty, buckets(old).available_qty), (0, 5, 0)
		)
		self.assertEqual(buckets(fresh).reserved_qty, 3)
		self.assertEqual(frappe.db.get_value("Stock Batch", old, "status"), "Expired")
		self.assert_ledger_ok()

	def test_expired_reservation_without_other_stock_is_flagged(self):
		old = batch(self.variant, qty=2, expiry_days=300)
		self.reserve(2)
		frappe.db.set_value("Stock Batch", old, "expiry_date", add_days(today(), -1))
		stats = inventory.expire_batches()
		self.assertEqual(stats["unresolved"], 2)
		self.assertEqual(buckets(old).expired_qty, 2)
		self.assertEqual(frappe.db.get_value("Sales Order Item", self.row, "item_status"), "Pending")
		self.assertTrue(
			frappe.db.exists("Comment", {"reference_name": self.order.name, "content": ("like", "%expired%")})
		)
		self.assert_ledger_ok()

	def test_short_dated_reservation_swapped_only_when_better_stock_exists(self):
		soon = batch(self.variant, qty=4, expiry_days=300)
		self.reserve(2)
		frappe.db.set_value("Stock Batch", soon, "expiry_date", add_days(today(), 60))  # now short-dated
		self.assertEqual(inventory.expire_batches()["moved"], 0)  # nothing better: keep
		self.assertEqual(buckets(soon).reserved_qty, 2)
		better = batch(self.variant, qty=4, expiry_days=800)
		self.assertEqual(inventory.expire_batches()["moved"], 2)
		self.assertEqual((buckets(soon).reserved_qty, buckets(better).reserved_qty), (0, 2))
		self.assertEqual(buckets(soon).available_qty, 4)  # not expired yet, just not sellable
		self.assert_ledger_ok()


# ---------------------------------------------------------------------- cache & ledger
class TestLedger(Phase9Case):
	def test_rebuild_repairs_inventory_cache(self):
		batch(self.variant, qty=7)
		inv = frappe.db.get_value("Inventory", {"product_variant": self.variant, "warehouse": WH}, "name")
		frappe.db.set_value("Inventory", inv, "available_qty", 1)
		self.assertEqual(inventory.rebuild_inventory(self.variant), 1)
		self.assertEqual(frappe.db.get_value("Inventory", inv, "available_qty"), 7)

	def test_check_ledger_detects_tampering(self):
		b = batch(self.variant, qty=5)
		frappe.db.set_value("Stock Batch", b, "available_qty", 4)
		[problem] = inventory.check_ledger(b)
		self.assertTrue(any("Available" in i for i in problem["issues"]))
		frappe.db.set_value("Stock Batch", b, "available_qty", 5)  # tests in a class share one transaction

	def test_invariant_holds_after_random_operations(self):
		rng = random.Random(20261211)
		variants = [self.variant, variant_for(self.product.name, -1.5)]
		order_rows = {v: f.make_sales_order(customer=self.customer, variant=v, qty=20) for v in variants}
		batches = [
			batch(v, qty=rng.randint(5, 15), expiry_days=rng.randint(200, 900))
			for v in variants
			for _ in range(2)
		]

		def op():
			kind = rng.choice(["receive", "reserve", "release", "sell", "gain", "loss", "damage", "expire"])
			v = rng.choice(variants)
			so = order_rows[v]
			if kind == "receive":
				batches.append(batch(v, qty=rng.randint(1, 10), expiry_days=rng.randint(200, 900)))
			elif kind == "reserve":
				allocation.reserve(v, rng.randint(1, 6), "Sales Order", so.name, so.items[0].name)
			elif kind == "release":
				allocation.release("Sales Order", so.name)
			elif kind == "sell":
				allocation.sell("Sales Order", so.name)
			elif kind == "expire":
				b = rng.choice(batches)
				frappe.db.set_value("Stock Batch", b, "expiry_date", add_days(today(), rng.choice([-1, 60])))
				inventory.expire_batches()
			else:
				b = rng.choice(batches)
				avail = cint(frappe.db.get_value("Stock Batch", b, "available_qty"))
				adjustment = {"gain": "Count Gain", "loss": "Count Loss", "damage": "Damage"}[kind]
				if adjustment == "Count Gain" or avail:
					inventory.adjust(b, adjustment, rng.randint(1, max(avail, 1)), "random op")
			return kind

		seen = set()
		for _ in range(120):
			seen.add(op())
			problems = [p for b in batches for p in inventory.check_ledger(b)]
			self.assertEqual(problems, [], msg=f"after {seen}")
		self.assertEqual(inventory.rebuild_inventory(), 0)
		self.assertGreaterEqual(len(seen), 7)
		for b in batches:  # never negative, never beyond what was received
			q = buckets(b)
			self.assertTrue(all(cint(q[k]) >= 0 for k in q))
