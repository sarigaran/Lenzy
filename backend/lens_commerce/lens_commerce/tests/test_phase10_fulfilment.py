"""Phase 10: order state machine (every allowed / denied move), router, fulfilment lifecycle,
shipments, order status aggregation, customer cancel and order emails."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, cint, today

from lens_commerce.api.v1 import orders as orders_api
from lens_commerce.api.v1 import supplier as supplier_api
from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import (
	allocation,
	checkout,
	fulfilment,
	inventory,
	notifications,
	purchasing,
)
from lens_commerce.services import cart as cart_service
from lens_commerce.services import order_state_machine as osm
from lens_commerce.tests import factories as f
from lens_commerce.tests.test_phase3_auth_permissions import make_staff
from lens_commerce.tests.test_phase4_catalog import variant_for
from lens_commerce.tests.test_phase6_checkout import Phase6Case, set_settings, stock
from lens_commerce.tests.test_phase8_purchasing import listing, supplier_user


def history(order):
	return frappe.get_all(
		"Order Status History",
		filters={"sales_order": order},
		fields=["from_status", "to_status", "reason", "source"],
		order_by="creation asc, name asc",
	)


def dispatch_line(row, qty=None):
	return {
		"item": row.name,
		"qty": qty or row.confirmed_qty or row.qty,
		"batch_no": f.uid("LOT"),
		"manufacturing_date": add_days(today(), -20),
		"expiry_date": add_days(today(), 500),
	}


class Phase10Case(Phase6Case):
	def setUp(self):
		super().setUp()
		set_settings(rx_required_mode="Optional", allow_direct_supplier_shipping=1)
		self.address = f.make_address(self.customer).name
		self.mails = []
		for target in (purchasing, notifications):
			p = patch.object(target, "_send", side_effect=lambda **kw: self.mails.append(kw))
			p.start()
			self.addCleanup(p.stop)
		notifications.reset()

	def tearDown(self):
		notifications.reset()
		super().tearDown()

	def place(self, *pairs):
		"""pairs: (right sph, left sph, qty) added to the cart; returns the placed order name."""
		for right, left, qty in pairs:
			cart_service.add_item(
				self.customer,
				self.product.slug,
				right={"params": {"sph": right, "bc": 8.6, "dia": 14.2}, "qty": qty},
				left={"params": {"sph": left, "bc": 8.6, "dia": 14.2}, "qty": qty},
			)
		order, _ = checkout.place_order(
			self.customer,
			shipping_address=self.address,
			payment_method="COD",
			idempotency_key=frappe.generate_hash(length=16),
		)
		self.assertEqual(frappe.db.get_value("Sales Order", order, "status"), "Processing")
		return order

	def status(self, order):
		return frappe.db.get_value("Sales Order", order, "status")

	def fuls(self, order, **filters):
		return frappe.get_all(
			"Fulfilment",
			filters={"sales_order": order, **filters},
			fields=["name", "source_type", "fulfilment_method", "status", "purchase_order", "supplier"],
			order_by="creation asc",
		)

	def ship_own(self, ful):
		fulfilment.pack(ful)
		return fulfilment.ship(ful, "BlueDart", f.uid("AWB"), frappe.generate_hash(length=16))["shipment"]


# ---------------------------------------------------------------------- state machine
class TestTransitionMap(Phase10Case):
	def test_every_allowed_and_denied_transition(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1, submit=True)
		checked = 0
		with patch.object(osm, "_guard"):
			for current in osm.STATUSES:
				for target in osm.STATUSES:
					frappe.db.set_value("Sales Order", so.name, "status", current)
					allowed = target in osm.TRANSITIONS[current]
					self.assertEqual(osm.can_transition(current, target), allowed)
					if allowed:
						self.assertEqual(osm.transition(so.name, target, reason="map test"), target)
						self.assertEqual(self.status(so.name), target)
						last = history(so.name)[-1]
						self.assertEqual((last.from_status, last.to_status), (current, target))
					else:
						with self.assertRaises(InvalidTransitionError, msg=f"{current} -> {target}"):
							osm.transition(so.name, target)
						self.assertEqual(self.status(so.name), current)
					checked += 1
		self.assertEqual(checked, len(osm.STATUSES) ** 2)

	def test_unknown_status_and_source_rejected(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1, submit=True)
		with self.assertRaises(frappe.ValidationError):
			osm.transition(so.name, "Teleported")
		with self.assertRaises(frappe.ValidationError):
			osm.transition(so.name, "Cancelled", source="Martian")

	def test_force_needs_lens_admin_and_reason(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1, submit=True)
		frappe.db.set_value("Sales Order", so.name, "status", "Processing")
		manager = make_staff("Order Manager")
		frappe.set_user(manager)
		try:
			with self.assertRaises(frappe.PermissionError):
				osm.transition(so.name, "Delivered", source="Admin", reason="courier confirmed", force=True)
		finally:
			frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			osm.transition(so.name, "Delivered", source="Admin", reason="ok", force=True)
		osm.transition(so.name, "Shipped", source="Admin", reason="courier portal shows shipped", force=True)
		self.assertEqual(self.status(so.name), "Shipped")
		self.assertTrue(history(so.name)[-1].reason.startswith("FORCED:"))

	def test_guards_follow_fulfilments(self):
		listing(f.make_supplier().name, self.product.name, self.variant)
		order = self.place((-2.0, -2.0, 1))  # no own stock at checkout
		with self.assertRaises(InvalidTransitionError):
			osm.transition(order, "Supplier Assigned", source="Admin")
		stock(self.variant, qty=5)
		fulfilment.route_order(order)  # stock arrived: own stock beats the supplier
		self.assertEqual(self.status(order), "Confirmed")
		with self.assertRaises(InvalidTransitionError):
			osm.transition(order, "Dispatched", source="Admin")
		self.ship_own(self.fuls(order)[0].name)
		self.assertEqual(self.status(order), "Dispatched")
		frappe.db.set_value("Sales Order", order, "status", "Confirmed")  # pretend it lagged behind
		with self.assertRaisesRegex(InvalidTransitionError, "already been shipped"):
			osm.transition(order, "Cancelled", source="Admin")


# ---------------------------------------------------------------------- router
class TestRouter(Phase10Case):
	def test_own_stock_only_skips_purchase_orders(self):
		batch = stock(self.variant, qty=5)
		order = self.place((-2.0, -2.0, 1))
		res = fulfilment.route_order(order)
		self.assertEqual(res["purchase_orders"], [])
		self.assertEqual(len(res["own_fulfilments"]), 1)
		ful = frappe.get_doc("Fulfilment", res["own_fulfilments"][0])
		self.assertEqual(
			(ful.source_type, ful.fulfilment_method, ful.status), ("Own Stock", "From Stock", "Confirmed")
		)
		self.assertEqual({r.stock_batch for r in ful.items}, {batch})
		self.assertEqual(sum(cint(r.qty) for r in ful.items), 2)
		self.assertEqual([h.to_status for h in history(order)][-2:], ["Supplier Assigned", "Confirmed"])
		self.assertEqual(frappe.db.get_value("Sales Order", order, "fulfilment_method"), "From Stock")
		# routing again changes nothing
		again = fulfilment.route_order(order)
		self.assertEqual((again["own_fulfilments"], again["purchase_orders"]), ([], []))
		self.assertEqual(len(self.fuls(order)), 1)

	def test_stock_arriving_after_checkout_is_used_before_suppliers(self):
		sup = f.make_supplier().name
		listing(sup, self.product.name, self.variant)
		order = self.place((-2.0, -2.0, 1))  # nothing reserved at checkout
		stock(self.variant, qty=5)
		res = fulfilment.route_order(order)
		self.assertEqual(res["purchase_orders"], [])
		self.assertEqual(self.status(order), "Confirmed")

	def test_rejected_po_without_alternative_goes_back_to_supplier_assigned(self):
		sup = f.make_supplier().name
		listing(sup, self.product.name, self.variant)
		order = self.place((-2.0, -2.0, 1))
		res = fulfilment.route_order(order)
		self.assertEqual(self.status(order), "Purchase Order Created")
		out = purchasing.reject(res["purchase_orders"][0], "out of stock")
		self.assertEqual(out["rerouted_to"], [])
		self.assertEqual(self.status(order), "Supplier Assigned")
		# a new supplier appears: routing again sends a PO and the order moves forward again
		listing(f.make_supplier().name, self.product.name, self.variant)
		fulfilment.route_order(order)
		self.assertEqual(self.status(order), "Purchase Order Created")

	def test_rx_orders_are_not_routed(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1, submit=True)
		frappe.db.set_value("Sales Order", so.name, "status", "Prescription Pending")
		with self.assertRaises(InvalidTransitionError):
			fulfilment.route_order(so.name)


# ---------------------------------------------------------------------- end to end
class TestSplitOrder(Phase10Case):
	def test_two_suppliers_and_own_stock_end_to_end(self):
		v_own = self.variant  # -2.00
		v_drop = variant_for(self.product.name, -1.5)
		v_wh = variant_for(self.product.name, -2.5)
		own_batch = stock(v_own, qty=5)
		sup_direct = f.make_supplier(direct=True).name
		sup_wh = f.make_supplier().name
		listing(sup_direct, self.product.name, v_drop, supports_direct_ship=1)
		listing(sup_wh, self.product.name, v_wh)
		order = self.place((-2.0, -1.5, 1), (-2.5, -2.5, 1))
		notifications.reset()

		# route: 1 own-stock fulfilment + drop-ship PO + back-to-back PO
		res = fulfilment.route_order(order)
		self.assertEqual(len(res["own_fulfilments"]), 1)
		self.assertEqual(len(res["purchase_orders"]), 2)
		self.assertEqual(self.status(order), "Purchase Order Created")
		self.assertEqual(frappe.db.get_value("Sales Order", order, "fulfilment_method"), "Mixed")
		by_method = {x.fulfilment_method: x for x in self.fuls(order)}
		self.assertEqual(set(by_method), {"From Stock", "Direct Supplier Ship", "Via Warehouse"})
		drop, via = by_method["Direct Supplier Ship"], by_method["Via Warehouse"]
		self.assertEqual((drop.supplier, via.supplier), (sup_direct, sup_wh))
		with self.assertRaises(InvalidTransitionError):
			fulfilment.pack(via.name)  # nothing received yet

		# both suppliers confirm -> Confirmed (one email)
		purchasing.confirm(drop.purchase_order)
		self.assertEqual(self.status(order), "Purchase Order Created")
		purchasing.confirm(via.purchase_order)
		self.assertEqual(self.status(order), "Confirmed")
		notifications.flush()
		self.assertEqual(
			[m["args"]["event"] for m in self.mails if m.get("template") == "order_update"], ["confirmed"]
		)

		# own stock leaves the warehouse: order waits for the others
		own_ship = self.ship_own(by_method["From Stock"].name)
		self.assertEqual(self.status(order), "Confirmed")
		self.assertFalse(orders_api_can_cancel(order, self.customer))

		# supplier 1 ships straight to the customer
		po_drop = frappe.get_doc("Purchase Order", drop.purchase_order)
		drop_ship = purchasing.add_dispatch(
			po_drop.name,
			"Delhivery",
			f.uid("AWB"),
			[dispatch_line(r) for r in po_drop.items],
			frappe.generate_hash(length=16),
		)["shipment"]
		self.assertEqual(self.status(order), "Confirmed")

		# supplier 2 ships to our warehouse; we receive, pack and ship
		po_wh = frappe.get_doc("Purchase Order", via.purchase_order)
		inbound = purchasing.add_dispatch(
			po_wh.name,
			"DTDC",
			f.uid("AWB"),
			[dispatch_line(r) for r in po_wh.items],
			frappe.generate_hash(length=16),
		)["shipment"]
		with self.assertRaises(InvalidTransitionError):
			fulfilment.update_shipment(inbound, "Delivered")  # inbound legs complete on receipt
		po_wh.reload()
		inventory.receive_purchase_order(
			po_wh.name, [{"item": r.name, "qty": r.dispatched_qty} for r in po_wh.items]
		)
		self.assertEqual(frappe.db.get_value("Fulfilment", via.name, "status"), "Received at Warehouse")
		self.assertEqual(frappe.db.get_value("Shipment", inbound, "status"), "Delivered")
		wh_ship = self.ship_own(via.name)
		self.assertEqual(self.status(order), "Dispatched")
		notifications.flush()
		self.assertEqual(self.mails[-1]["args"]["event"], "dispatched")
		self.assertEqual(len(self.mails[-1]["args"]["shipments"]), 3)

		# couriers move: Shipped only when every customer-bound shipment is moving
		fulfilment.update_shipment(own_ship, "In Transit", location="Chennai hub")
		fulfilment.update_shipment(wh_ship, "In Transit")
		self.assertEqual(self.status(order), "Dispatched")
		supplier = supplier_user(sup_direct)
		frappe.set_user(supplier)
		try:
			supplier_api.update_shipment(drop_ship, "In Transit", location="Delhi")
			with self.assertRaises(frappe.DoesNotExistError):
				supplier_api.update_shipment(wh_ship, "Delivered")
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self.status(order), "Shipped")

		# deliveries: stock is sold per fulfilment; the order completes with the last one
		fulfilment.update_shipment(own_ship, "Delivered")
		self.assertEqual(frappe.db.get_value("Stock Batch", own_batch, ["reserved_qty", "sold_qty"]), (0, 1))
		self.assertEqual(self.status(order), "Shipped")
		fulfilment.update_shipment(drop_ship, "Out for Delivery")
		fulfilment.update_shipment(drop_ship, "Delivered")
		fulfilment.update_shipment(wh_ship, "Delivered")
		self.assertEqual(self.status(order), "Delivered")

		so = frappe.get_doc("Sales Order", order)
		self.assertEqual(so.payment_status, "Paid")
		self.assertTrue(so.delivered_on)
		self.assertEqual({r.item_status for r in so.items}, {"Delivered"})
		self.assertEqual(frappe.db.get_value("Payment Record", {"sales_order": order}, "status"), "Captured")
		self.assertEqual({x.status for x in self.fuls(order)}, {"Delivered"})
		wh_batches = frappe.get_all(
			"Stock Batch", filters={"purchase_order": po_wh.name}, fields=["reserved_qty", "sold_qty"]
		)
		self.assertEqual(sum(b.sold_qty for b in wh_batches), 2)
		self.assertEqual(sum(b.reserved_qty for b in wh_batches), 0)
		for b in [
			own_batch,
			*frappe.get_all("Stock Batch", filters={"purchase_order": po_wh.name}, pluck="name"),
		]:
			self.assertEqual(inventory.check_ledger(b), [])
		self.assertEqual(
			[h.to_status for h in history(order)],
			[
				"Processing",
				"Supplier Assigned",
				"Purchase Order Created",
				"Confirmed",
				"Dispatched",
				"Shipped",
				"Delivered",
			],
		)
		notifications.flush()
		self.assertEqual(self.mails[-1]["args"]["event"], "delivered")

		# the customer sees all three shipments, without supplier or warehouse details
		view = orders_api_get(order, self.customer)
		self.assertEqual(len(view["shipments"]), 3)
		self.assertTrue(all(s["status"] == "Delivered" for s in view["shipments"]))
		self.assertNotIn(sup_direct, frappe.as_json(view))
		self.assertNotIn(sup_wh, frappe.as_json(view))


def orders_api_get(order, customer):
	user = frappe.db.get_value("Customer Profile", customer, "user")
	frappe.set_user(user)
	try:
		return orders_api.get(order)["data"]
	finally:
		frappe.set_user("Administrator")


def orders_api_can_cancel(order, customer):
	return orders_api_get(order, customer)["can_cancel"]


# ---------------------------------------------------------------------- shipments & cancel
class TestShipmentsAndCancel(Phase10Case):
	def routed_own_order(self):
		self.batch = stock(self.variant, qty=5)
		order = self.place((-2.0, -2.0, 1))
		fulfilment.route_order(order)
		return order, self.fuls(order)[0].name

	def test_shipment_rules(self):
		order, ful = self.routed_own_order()
		with self.assertRaises(InvalidTransitionError):
			fulfilment.ship(ful, "BlueDart", "AWB1", frappe.generate_hash(length=16))  # not packed
		fulfilment.pack(ful)
		key = frappe.generate_hash(length=16)
		first = fulfilment.ship(ful, "BlueDart", f.uid("AWB"), key)
		self.assertEqual(
			fulfilment.ship(ful, "BlueDart", "OTHER", key), {"shipment": first["shipment"], "created": False}
		)
		ship = first["shipment"]
		fulfilment.update_shipment(ship, "Out for Delivery")
		with self.assertRaises(InvalidTransitionError):
			fulfilment.update_shipment(ship, "In Transit")  # no going back
		with self.assertRaises(frappe.ValidationError):
			fulfilment.update_shipment(ship, "Teleported")
		with self.assertRaises(frappe.ValidationError):
			fulfilment.update_shipment(ship, "Delivered", event_time=add_days(today(), 2))
		fulfilment.update_shipment(ship, "Delivery Failed", remarks="customer not home")
		self.assertEqual(self.status(order), "Shipped")
		fulfilment.update_shipment(ship, "Delivered")
		with self.assertRaises(InvalidTransitionError):
			fulfilment.update_shipment(ship, "In Transit")
		self.assertEqual(self.status(order), "Delivered")
		events = frappe.get_doc("Shipment", ship).tracking_events
		self.assertEqual(
			[e.status for e in events], ["Dispatched", "Out for Delivery", "Delivery Failed", "Delivered"]
		)

	def test_customer_cancel_until_packed(self):
		order, ful = self.routed_own_order()
		user = frappe.db.get_value("Customer Profile", self.customer, "user")
		self.assertTrue(orders_api_can_cancel(order, self.customer))
		fulfilment.pack(ful)
		self.assertFalse(orders_api_can_cancel(order, self.customer))
		frappe.set_user(user)
		try:
			with self.assertRaises(InvalidTransitionError):
				orders_api.cancel(order, "changed my mind")
		finally:
			frappe.set_user("Administrator")

	def test_customer_cancel_releases_stock_and_cancels_fulfilment(self):
		order, ful = self.routed_own_order()
		other = f.make_customer().name
		frappe.set_user(frappe.db.get_value("Customer Profile", other, "user"))
		try:
			with self.assertRaises(frappe.DoesNotExistError):
				orders_api.cancel(order)
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(frappe.db.get_value("Customer Profile", self.customer, "user"))
		try:
			data = orders_api.cancel(order, "ordered the wrong power")["data"]
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(data["status"], "Cancelled")
		self.assertFalse(data["can_cancel"])
		self.assertEqual(frappe.db.get_value("Fulfilment", ful, "status"), "Cancelled")
		self.assertEqual(frappe.db.get_value("Stock Batch", self.batch, "reserved_qty"), 0)
		self.assertIn("ordered the wrong power", history(order)[-1].reason)
		notifications.flush()
		self.assertEqual(self.mails[-1]["args"]["event"], "cancelled")

	def test_packing_needs_reserved_stock(self):
		order, ful = self.routed_own_order()
		allocation.release("Sales Order", order)
		with self.assertRaisesRegex(frappe.ValidationError, "no longer reserved"):
			fulfilment.pack(ful)


# ---------------------------------------------------------------------- notifications
class TestNotifications(Phase10Case):
	def test_one_email_per_request(self):
		self.assertEqual(notifications.event_for([("Pending", "Processing")]), "placed")
		self.assertEqual(
			notifications.event_for(
				[
					("Pending", "Prescription Under Review"),
					("Prescription Under Review", "Prescription Approved"),
					("Prescription Approved", "Processing"),
				]
			),
			"placed",
		)
		self.assertEqual(notifications.event_for([("Pending", "Cancelled")]), "cancelled")
		self.assertEqual(notifications.event_for([("Prescription Approved", "Processing")]), "rx_approved")
		self.assertEqual(
			notifications.event_for(
				[("Processing", "Supplier Assigned"), ("Supplier Assigned", "Confirmed")]
			),
			"confirmed",
		)
		self.assertIsNone(notifications.event_for([("Dispatched", "Shipped")]))

	def test_placing_an_order_queues_one_placed_email(self):
		stock(self.variant, qty=5)
		order = self.place((-2.0, -2.0, 1))
		fulfilment.route_order(order)  # same request: Processing -> Supplier Assigned -> Confirmed
		notifications.flush()
		sent = [m for m in self.mails if m.get("template") == "order_update"]
		self.assertEqual(len(sent), 1)
		self.assertEqual(sent[0]["args"]["event"], "placed")
		self.assertEqual(sent[0]["reference_name"], order)
		self.assertEqual(
			sent[0]["recipients"], [frappe.db.get_value("Customer Profile", self.customer, "email")]
		)
		# rendering works and leaks nothing internal
		html = frappe.render_template("templates/emails/order_update.html", sent[0]["args"])
		self.assertIn(order, html)
		notifications.flush()
		self.assertEqual(len([m for m in self.mails if m.get("template") == "order_update"]), 1)

	def test_rolled_back_change_is_not_mailed(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1, submit=True)
		frappe.db.set_value("Sales Order", so.name, "status", "Confirmed")
		notifications.order_status_changed(so.name, "Processing", "Cancelled")  # never happened
		notifications.flush()
		self.assertEqual([m for m in self.mails if m.get("template") == "order_update"], [])


class TestDocumentCancelBlocked(Phase10Case):
	def test_desk_document_cancel_is_blocked(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1, submit=True)
		with self.assertRaisesRegex(frappe.ValidationError, "Change Status"):
			so.cancel()
		self.assertEqual(frappe.db.get_value("Sales Order", so.name, "docstatus"), 1)
