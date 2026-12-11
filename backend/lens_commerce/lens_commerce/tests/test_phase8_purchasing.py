"""Phase 8: supplier choice, purchase orders, supplier confirm/reject/dispatch, re-routing, supplier scoping."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, today

from lens_commerce.api.v1 import supplier as supplier_api
from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import checkout, purchasing
from lens_commerce.services import order_state_machine as osm
from lens_commerce.tests import factories as f
from lens_commerce.tests.test_phase3_auth_permissions import make_staff
from lens_commerce.tests.test_phase6_checkout import Phase6Case, set_settings


def listing(supplier, product, variant=None, cost=400, priority=0, status="In Stock", **kw):
	return frappe.get_doc(
		{
			"doctype": "Supplier Product",
			"supplier": supplier,
			"product": product,
			"product_variant": variant,
			"cost_price": cost,
			"priority": priority,
			"availability_status": status,
			"is_active": 1,
			**kw,
		}
	).insert()


def supplier_user(supplier):
	user = f.make_user()
	doc = frappe.get_doc("Supplier", supplier)
	doc.append("portal_users", {"user": user.name})
	doc.save()
	frappe.db.set_value("User", user.name, "user_type", "System User")
	return user.name


class Phase8Case(Phase6Case):
	def setUp(self):
		super().setUp()
		set_settings(rx_required_mode="Optional", allow_direct_supplier_shipping=1)
		self.address = f.make_address(self.customer).name
		# no own stock: every line has to come from a supplier
		self.sup_a = f.make_supplier(direct=True).name
		self.sup_b = f.make_supplier().name
		self.sp_a = listing(
			self.sup_a, self.product.name, self.variant, cost=380, priority=1, supports_direct_ship=1
		)
		self.sp_b = listing(self.sup_b, self.product.name, cost=420, priority=2)  # whole product
		self.mails = []
		mailer = patch.object(purchasing, "_send", side_effect=lambda **kw: self.mails.append(kw))
		mailer.start()
		self.addCleanup(mailer.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def order(self, qty=1):
		self.add_pair(qty=qty)
		order, _ = checkout.place_order(
			self.customer,
			shipping_address=self.address,
			payment_method="COD",
			idempotency_key=frappe.generate_hash(length=16),
		)
		self.assertEqual(frappe.db.get_value("Sales Order", order, "status"), "Processing")
		return order

	def pos(self, order, **filters):
		return frappe.get_all(
			"Purchase Order",
			filters={"sales_order": order, "docstatus": 1, **filters},
			fields=["name", "supplier", "status", "po_type", "fulfilment"],
			order_by="creation asc",
		)

	def as_user(self, user):
		frappe.set_user(user)


# ---------------------------------------------------------------------- supplier choice
class TestSupplierChoice(Phase8Case):
	def test_ranking_and_exclusions(self):
		self.assertEqual(
			[c.supplier for c in purchasing.candidates(self.variant, 2)], [self.sup_a, self.sup_b]
		)
		self.assertEqual(
			[c.supplier for c in purchasing.candidates(self.variant, 2, exclude={self.sup_a})], [self.sup_b]
		)
		# limited stock below the requested qty, expired licence and inactive listing are skipped
		frappe.db.set_value(
			"Supplier Product", self.sp_a.name, {"availability_status": "Limited", "available_qty": 1}
		)
		self.assertEqual([c.supplier for c in purchasing.candidates(self.variant, 2)], [self.sup_b])
		frappe.db.set_value("Supplier", self.sup_b, "license_valid_till", add_days(today(), -1))
		self.assertEqual([c.supplier for c in purchasing.candidates(self.variant, 2)], [])

	def test_purchase_orders_for_uncovered_lines(self):
		order = self.order(qty=2)
		result = purchasing.create_supplier_orders(order)
		[po] = self.pos(order)
		self.assertEqual(result["purchase_orders"], [po.name])
		self.assertEqual((po.supplier, po.status, po.po_type), (self.sup_a, "Sent", "Drop Ship"))
		doc = frappe.get_doc("Purchase Order", po.name)
		self.assertEqual(sum(r.qty for r in doc.items), 4)  # both eyes x 2
		self.assertEqual(doc.items[0].unit_cost, 380)
		self.assertTrue(doc.ship_to_address_snapshot)
		ful = frappe.get_doc("Fulfilment", po.fulfilment)
		self.assertEqual(
			(ful.fulfilment_method, ful.status, ful.purchase_order),
			("Direct Supplier Ship", "PO Created", po.name),
		)
		items = frappe.get_all("Sales Order Item", {"parent": order}, ["assigned_supplier", "item_status"])
		self.assertEqual({(i.assigned_supplier, i.item_status) for i in items}, {(self.sup_a, "Ordered")})
		# nothing left to cover: a second call raises no duplicate PO
		self.assertEqual(purchasing.create_supplier_orders(order)["purchase_orders"], [])
		# supplier emailed; rendered mail carries no customer email
		[mail] = self.mails
		self.assertEqual(mail["recipients"], [frappe.db.get_value("Supplier", self.sup_a, "email")])
		html = frappe.render_template("templates/emails/purchase_order.html", mail["args"])
		self.assertIn(po.name, html)
		self.assertNotIn(frappe.db.get_value("Customer Profile", self.customer, "email"), html)

	def test_own_stock_is_not_purchased(self):
		from lens_commerce.tests.test_phase6_checkout import stock

		stock(self.variant, 10)
		order = self.order()
		self.assertEqual(purchasing.create_supplier_orders(order)["purchase_orders"], [])

	def test_via_warehouse_when_direct_not_allowed(self):
		set_settings(allow_direct_supplier_shipping=0)
		order = self.order()
		purchasing.create_supplier_orders(order)
		[po] = self.pos(order)
		self.assertEqual(
			(po.po_type, frappe.db.get_value("Fulfilment", po.fulfilment, "fulfilment_method")),
			("Back-to-Back", "Via Warehouse"),
		)


# ---------------------------------------------------------------------- supplier actions
class TestSupplierActions(Phase8Case):
	def setUp(self):
		super().setUp()
		self.user_a = supplier_user(self.sup_a)
		self.user_b = supplier_user(self.sup_b)
		self.order_name = self.order()
		purchasing.create_supplier_orders(self.order_name)
		[self.po] = self.pos(self.order_name)

	def test_supplier_a_cannot_see_supplier_b(self):
		self.as_user(self.user_b)
		self.assertEqual(frappe.get_list("Purchase Order", filters={"name": self.po.name}), [])
		self.assertFalse(frappe.has_permission("Purchase Order", "read", self.po.name))
		self.assertFalse(frappe.has_permission("Fulfilment", "read", self.po.fulfilment))
		self.assertEqual(supplier_api.list_purchase_orders()["data"], [])
		for call in (
			lambda: supplier_api.get_purchase_order(self.po.name),
			lambda: supplier_api.confirm_purchase_order(self.po.name),
			lambda: supplier_api.reject_purchase_order(self.po.name, "not mine"),
		):
			with self.assertRaises(frappe.DoesNotExistError):
				call()
		self.as_user(self.user_a)
		self.assertTrue(frappe.has_permission("Purchase Order", "read", self.po.name))
		self.assertEqual([r["id"] for r in supplier_api.list_purchase_orders()["data"]], [self.po.name])

	def test_customers_and_other_staff_cannot_use_supplier_api(self):
		frappe.set_user(frappe.db.get_value("Customer Profile", self.customer, "user"))
		with self.assertRaises(frappe.PermissionError):
			supplier_api.list_purchase_orders()
		self.as_user(make_staff("Support Agent"))
		with self.assertRaises(frappe.PermissionError):
			supplier_api.get_purchase_order(self.po.name)

	def test_supplier_view_is_minimal(self):
		self.as_user(self.user_a)
		view = supplier_api.get_purchase_order(self.po.name)["data"]
		self.assertEqual(view["ship_to"]["type"], "Customer")
		blob = frappe.as_json(view)
		self.assertNotIn(frappe.db.get_value("Customer Profile", self.customer, "email"), blob)
		self.assertNotIn("grand_total", blob)
		self.assertNotIn("prescription", blob)

	def test_reject_reroutes_to_next_supplier(self):
		self.as_user(self.user_a)
		out = supplier_api.reject_purchase_order(self.po.name, "Discontinued by manufacturer")["data"]
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Purchase Order", self.po.name, "status"), "Rejected")
		self.assertEqual(frappe.db.get_value("Fulfilment", self.po.fulfilment, "status"), "Cancelled")
		[new] = self.pos(self.order_name, status="Sent")
		self.assertEqual(out["rerouted_to"], [new.name])
		self.assertEqual(
			(new.supplier, new.po_type), (self.sup_b, "Back-to-Back")
		)  # B has no direct shipping
		items = frappe.get_all(
			"Sales Order Item", {"parent": self.order_name}, ["assigned_supplier", "item_status"]
		)
		self.assertEqual({(i.assigned_supplier, i.item_status) for i in items}, {(self.sup_b, "Ordered")})

		# B rejects too: nobody left, the order gets a note instead of a PO
		self.as_user(self.user_b)
		out = supplier_api.reject_purchase_order(new.name, "Out of stock")["data"]
		frappe.set_user("Administrator")
		self.assertEqual((out["rerouted_to"], len(out["unassigned"])), ([], 2))
		self.assertTrue(
			frappe.db.exists(
				"Comment", {"reference_name": self.order_name, "content": ("like", "No supplier available%")}
			)
		)

	def test_partial_confirmation_reroutes_remainder(self):
		doc = frappe.get_doc("Purchase Order", self.po.name)
		first, second = doc.items
		self.as_user(self.user_a)
		out = supplier_api.confirm_purchase_order(
			self.po.name,
			lines=[{"item": first.name, "confirmed_qty": 1}, {"item": second.name, "confirmed_qty": 0}],
			supplier_reference="SA-991",
			expected_dispatch_date=add_days(today(), 2),
		)["data"]
		frappe.set_user("Administrator")
		self.assertEqual(out["status"], "Partially Confirmed")
		[new] = self.pos(self.order_name, status="Sent")
		self.assertEqual(new.supplier, self.sup_b)
		self.assertEqual(
			[r.sales_order_item for r in frappe.get_doc("Purchase Order", new.name).items],
			[second.sales_order_item],
		)
		ful = frappe.get_doc("Fulfilment", self.po.fulfilment)
		self.assertEqual([(r.sales_order_item, r.qty) for r in ful.items], [(first.sales_order_item, 1)])

	def test_confirm_and_dispatch(self):
		self.as_user(self.user_a)
		with self.assertRaises(InvalidTransitionError):
			supplier_api.add_dispatch(self.po.name, "BlueDart", "AWB1", [], "dispatch-key-1")
		self.assertEqual(supplier_api.confirm_purchase_order(self.po.name)["data"]["status"], "Confirmed")
		with self.assertRaises(InvalidTransitionError):
			supplier_api.reject_purchase_order(self.po.name, "too late")

		doc = frappe.get_doc("Purchase Order", self.po.name)
		short = [
			{
				"item": r.name,
				"qty": r.qty,
				"batch_no": "LOT-1",
				"manufacturing_date": add_days(today(), -30),
				"expiry_date": add_days(today(), 30),
			}
			for r in doc.items
		]
		with self.assertRaises(frappe.ValidationError):  # below min shelf life (180 days)
			supplier_api.add_dispatch(self.po.name, "BlueDart", "AWB1", short, "dispatch-key-1")
		good = [{**ln, "expiry_date": add_days(today(), 400)} for ln in short]
		out = supplier_api.add_dispatch(self.po.name, "BlueDart", "awb1", good, "dispatch-key-1")["data"]
		self.assertTrue(out["created"])
		again = supplier_api.add_dispatch(self.po.name, "BlueDart", "AWB1", good, "dispatch-key-1")["data"]
		self.assertEqual((again["shipment"], again["created"]), (out["shipment"], False))
		frappe.set_user("Administrator")

		ship = frappe.get_doc("Shipment", out["shipment"])
		self.assertEqual(
			(ship.leg, ship.status, ship.tracking_number, ship.supplier),
			("Supplier to Customer", "Dispatched", "AWB1", self.sup_a),
		)
		self.assertEqual(frappe.db.get_value("Purchase Order", self.po.name, "status"), "Dispatched")
		self.assertEqual(
			frappe.db.get_value("Fulfilment", self.po.fulfilment, "status"), "Dispatched by Supplier"
		)
		self.assertEqual(
			set(frappe.get_all("Sales Order Item", {"parent": self.order_name}, pluck="item_status")),
			{"Dispatched"},
		)
		po = frappe.get_doc("Purchase Order", self.po.name)
		self.assertEqual({(r.batch_no, r.dispatched_qty) for r in po.items}, {("LOT-1", 1)})

	def test_supplier_cannot_edit_submitted_po_directly(self):
		self.as_user(self.user_a)
		doc = frappe.get_doc("Purchase Order", self.po.name)
		doc.items[0].confirmed_qty = 1
		doc.supplier_reference = "sneaky"
		with self.assertRaises(frappe.PermissionError):
			doc.save()

	def test_availability_updates_own_listings_only(self):
		self.as_user(self.user_a)
		out = supplier_api.update_availability(
			[
				{
					"product_variant": self.variant,
					"availability_status": "Limited",
					"available_qty": 3,
					"cost_price": 390,
				},
				{"id": self.sp_b.name, "available_qty": 1},  # supplier B's listing
				{"product_variant": self.variant, "availability_status": "Gone"},
			]
		)["data"]
		self.assertEqual(out["updated"], 1)
		self.assertEqual([e["row"] for e in out["errors"]], [2, 3])
		sp = frappe.get_doc("Supplier Product", self.sp_a.name)
		self.assertEqual((sp.availability_status, sp.available_qty, sp.cost_price), ("Limited", 3, 390))
		with self.assertRaises(frappe.DoesNotExistError):
			supplier_api.update_availability([], supplier=self.sup_b)
		# Desk edit: availability is fine, priority is not
		sp.available_qty = 5
		sp.save()
		sp.priority = 9
		with self.assertRaises(frappe.PermissionError):
			sp.save()

	def test_order_cancel_cancels_open_po(self):
		osm.transition(self.order_name, "Cancelled", source="Customer", reason="Changed my mind")
		self.assertEqual(frappe.db.get_value("Purchase Order", self.po.name, "status"), "Cancelled")
		self.assertEqual(frappe.db.get_value("Fulfilment", self.po.fulfilment, "status"), "Cancelled")
		self.assertEqual(
			[m["reference_name"] for m in self.mails], [self.po.name, self.po.name]
		)  # new + cancelled
		self.assertIn("cancelled", self.mails[-1]["subject"])
		with self.assertRaises(InvalidTransitionError):
			purchasing.create_supplier_orders(self.order_name)

	def test_expired_licence_blocks_new_po(self):
		frappe.db.set_value("Supplier", self.sup_b, "license_valid_till", add_days(today(), -1))
		frappe.clear_document_cache("Supplier", self.sup_b)
		self.as_user(self.user_a)
		out = supplier_api.reject_purchase_order(self.po.name, "Cannot supply")["data"]
		self.assertEqual(out["rerouted_to"], [])

	def test_sla_alert_once_for_unconfirmed_po(self):
		manager = make_staff("Purchase Manager")
		self.mails.clear()
		ago = frappe.utils.add_to_date(frappe.utils.now_datetime(), hours=-(purchasing.SLA_HOURS + 0.5))
		frappe.db.set_value("Purchase Order", self.po.name, "creation", ago, update_modified=False)
		purchasing.send_sla_alerts()
		[mail] = self.mails
		self.assertIn(manager, mail["recipients"])
		self.assertIn(self.po.name, mail["message"])
		# outside the one-hour window: no repeat alert
		older = frappe.utils.add_to_date(ago, hours=-2)
		frappe.db.set_value("Purchase Order", self.po.name, "creation", older, update_modified=False)
		purchasing.send_sla_alerts()
		self.assertEqual(len(self.mails), 1)
