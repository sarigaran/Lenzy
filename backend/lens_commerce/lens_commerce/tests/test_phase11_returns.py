"""Phase 11: returns (window, quantities, workflow), quarantine stock, refunds (never more than paid),
shipment tracking timeline."""

from unittest.mock import patch

import frappe
from frappe.utils import add_days, add_to_date, cint, flt, now_datetime, today

from lens_commerce.api.v1 import admin as admin_api
from lens_commerce.api.v1 import returns as returns_api
from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import fulfilment, inventory, notifications, purchasing, returns
from lens_commerce.services import order_state_machine as osm
from lens_commerce.tests import factories as f
from lens_commerce.tests.test_phase3_auth_permissions import make_staff
from lens_commerce.tests.test_phase4_catalog import variant_for
from lens_commerce.tests.test_phase6_checkout import stock
from lens_commerce.tests.test_phase8_purchasing import listing
from lens_commerce.tests.test_phase10_fulfilment import Phase10Case, dispatch_line, orders_api_get


class Phase11Case(Phase10Case):
	def delivered(self, qty=1, sph=-2.0):
		"""An own-stock order (one pair) delivered today. Returns (order, batch)."""
		batch = stock(variant_for(self.product.name, sph), qty=10)
		order = self.place((sph, sph, qty))
		fulfilment.route_order(order)
		ship = self.ship_own(self.fuls(order)[0].name)
		fulfilment.update_shipment(ship, "Delivered")
		self.assertEqual(self.status(order), "Delivered")
		notifications.reset()  # later emails are not merged with the order's own
		return order, batch

	def lines(self, order):
		return frappe.get_all(
			"Sales Order Item",
			filters={"parent": order, "parenttype": "Sales Order"},
			fields=["name", "qty", "amount", "returned_qty", "item_status"],
			order_by="idx",
		)

	def request(self, order, qty=None, reason="Wrong Power Delivered", **kw):
		items = [{"item": ln.name, "qty": qty or ln.qty} for ln in self.lines(order)]
		return returns.create(self.customer, order, items, reason, **kw)

	def rows(self, ret):
		return frappe.get_doc("Return Request", ret).items

	def through_receipt(self, ret, condition="Sealed"):
		returns.approve(ret)
		returns.schedule_pickup(ret, "BlueDart", f.uid("RTN"))
		returns.receive(ret, [{"row": r.name, "qty": r.qty, "condition": condition} for r in self.rows(ret)])

	def buckets(self, batch):
		return frappe.db.get_value(
			"Stock Batch",
			batch,
			["available_qty", "reserved_qty", "sold_qty", "damaged_qty", "returned_qty", "received_qty"],
			as_dict=True,
		)


# ---------------------------------------------------------------------- eligibility
class TestEligibility(Phase11Case):
	def test_return_outside_window_is_rejected(self):
		order, _ = self.delivered()
		window = returns.window_days()
		frappe.db.set_value(
			"Sales Order", order, "delivered_on", add_to_date(now_datetime(), days=-(window + 1))
		)
		self.assertFalse(orders_api_get(order, self.customer)["can_return"])
		with self.assertRaisesRegex(frappe.ValidationError, "return window"):
			self.request(order)
		# last day of the window still counts
		frappe.db.set_value("Sales Order", order, "delivered_on", add_to_date(now_datetime(), days=-window))
		self.assertTrue(orders_api_get(order, self.customer)["can_return"])
		self.request(order)
		self.assertEqual(self.status(order), "Return Requested")

	def test_only_delivered_orders_and_own_orders(self):
		stock(self.variant, qty=5)
		order = self.place((-2.0, -2.0, 1))
		with self.assertRaisesRegex(frappe.ValidationError, "delivered orders"):
			self.request(order)
		other = f.make_customer().name
		with self.assertRaises(frappe.DoesNotExistError):
			returns.create(other, order, [{"item": self.lines(order)[0].name, "qty": 1}], "Defective")

	def test_quantities_are_capped(self):
		order, _ = self.delivered(qty=2)
		line = self.lines(order)[0]
		with self.assertRaisesRegex(frappe.ValidationError, "at most 2"):
			returns.create(self.customer, order, [{"item": line.name, "qty": 3}], "Defective")
		returns.create(self.customer, order, [{"item": line.name, "qty": 1}], "Defective")
		with self.assertRaisesRegex(frappe.ValidationError, "at most 1"):
			returns.create(self.customer, order, [{"item": line.name, "qty": 2}], "Defective")
		with self.assertRaises(frappe.ValidationError):
			returns.create(self.customer, order, [{"item": line.name, "qty": 1}] * 2, "Defective")
		with self.assertRaises(frappe.ValidationError):
			returns.create(self.customer, order, [{"item": line.name, "qty": 1}], "Other", description="")


# ---------------------------------------------------------------------- workflow + stock
class TestReturnFlow(Phase11Case):
	def test_sealed_return_restocks_and_refunds_in_full(self):
		order, batch = self.delivered()
		self.assertEqual(self.buckets(batch).sold_qty, 2)
		ret = self.request(order)
		self.assertEqual(self.status(order), "Return Requested")
		with self.assertRaises(InvalidTransitionError):
			returns.receive(ret, [])  # must be approved first
		self.through_receipt(ret)
		b = self.buckets(batch)
		self.assertEqual((b.sold_qty, b.returned_qty, b.available_qty), (0, 2, 8))  # quarantined
		ship = frappe.db.get_value("Return Request", ret, "return_shipment")
		self.assertEqual(
			frappe.db.get_value("Shipment", ship, ["leg", "status"]), ("Customer to Warehouse", "Delivered")
		)

		res = returns.inspect(ret, [{"row": r.name, "accepted_qty": r.received_qty} for r in self.rows(ret)])
		self.assertEqual((res["restocked"], res["written_off"]), (2, 0))
		b = self.buckets(batch)
		self.assertEqual((b.returned_qty, b.available_qty), (0, 10))
		self.assertEqual(self.status(order), "Returned")
		lines = self.lines(order)
		self.assertEqual({ln.item_status for ln in lines}, {"Returned"})
		self.assertEqual(res["refund_amount"], flt(sum(ln.amount for ln in lines), 2))

		with self.assertRaisesRegex(frappe.ValidationError, "cannot exceed"):
			returns.create_refund(ret, amount=res["refund_amount"] + 1)
		with self.assertRaisesRegex(frappe.ValidationError, "original method"):
			returns.create_refund(ret, refund_method="Original Method")
		refund = returns.create_refund(ret)["refund"]
		self.assertEqual(frappe.db.get_value("Return Request", ret, "status"), "Refund Initiated")
		with self.assertRaisesRegex(frappe.ValidationError, "UTR"):
			returns.process_refund(refund)
		returns.process_refund(refund, utr_reference="UTR123456")
		self.assertEqual(frappe.db.get_value("Return Request", ret, "status"), "Closed")
		# the goods are refunded in full; the cash-on-delivery fee is not, so the payment is partly refunded
		so = frappe.db.get_value(
			"Sales Order", order, ["payment_status", "cod_charge", "grand_total"], as_dict=True
		)
		self.assertGreater(so.cod_charge, 0)
		self.assertEqual(so.payment_status, "Partially Refunded")
		self.assertEqual(
			flt(so.grand_total - returns.refunded_total({"sales_order": order}), 2),
			flt(so.grand_total - res["refund_amount"], 2),
		)
		self.assertEqual(self.status(order), "Refunded")
		self.assertEqual(inventory.check_ledger(batch), [])
		self.assertEqual(
			[
				h.to_status
				for h in frappe.get_all(
					"Order Status History",
					filters={"sales_order": order},
					fields=["to_status"],
					order_by="creation",
				)
			][-3:],
			["Return Requested", "Returned", "Refunded"],
		)

	def test_opened_and_partly_accepted_units(self):
		order, batch = self.delivered()
		ret = self.request(order, reason="Defective")
		self.through_receipt(ret, condition="Opened")
		rows = self.rows(ret)
		res = returns.inspect(
			ret, [{"row": rows[0].name, "accepted_qty": 1}, {"row": rows[1].name, "accepted_qty": 0}]
		)
		self.assertEqual((res["restocked"], res["written_off"]), (0, 1))
		b = self.buckets(batch)
		self.assertEqual((b.damaged_qty, b.returned_qty, b.available_qty), (1, 1, 8))  # 1 still quarantined
		line = frappe.db.get_value(
			"Sales Order Item", rows[0].sales_order_item, ["amount", "qty"], as_dict=True
		)
		self.assertEqual(res["refund_amount"], flt(line.amount / line.qty, 2))
		self.assertEqual(inventory.check_ledger(batch), [])

	def test_rejected_return_goes_back_to_delivered_without_delivering_again(self):
		order, batch = self.delivered()
		so = frappe.db.get_value("Sales Order", order, ["delivered_on", "payment_status"], as_dict=True)
		ret = self.request(order)
		with self.assertRaises(frappe.ValidationError):
			returns.reject(ret, "no")
		returns.reject(ret, "Lenses were opened and used")
		self.assertEqual(self.status(order), "Delivered")
		after = frappe.db.get_value("Sales Order", order, ["delivered_on", "payment_status"], as_dict=True)
		self.assertEqual((after.delivered_on, after.payment_status), (so.delivered_on, so.payment_status))
		self.assertEqual(self.buckets(batch).sold_qty, 2)
		notifications.flush()
		self.assertEqual(self.mails[-1]["args"]["event"], "return_rejected")
		view = orders_api_get(order, self.customer)
		self.assertEqual(view["returns"][0]["rejection_reason"], "Lenses were opened and used")
		self.assertTrue(view["can_return"])  # the window is still open for a new request

	def test_nothing_accepted_closes_the_return(self):
		order, batch = self.delivered()
		ret = self.request(order)
		self.through_receipt(ret)
		res = returns.inspect(ret, [{"row": r.name, "accepted_qty": 0} for r in self.rows(ret)])
		self.assertEqual(res["status"], "Closed")
		self.assertEqual(self.status(order), "Delivered")
		self.assertEqual(self.buckets(batch).returned_qty, 2)  # held for staff to send back

	def test_supplier_shipped_return_is_quarantined_under_supplier_lot(self):
		v = variant_for(self.product.name, -1.5)
		sup = f.make_supplier(direct=True).name
		listing(sup, self.product.name, v, supports_direct_ship=1)
		order = self.place((-1.5, -1.5, 1))
		po = frappe.get_doc("Purchase Order", fulfilment.route_order(order)["purchase_orders"][0])
		purchasing.confirm(po.name)
		ship = purchasing.add_dispatch(
			po.name,
			"DTDC",
			f.uid("AWB"),
			[dispatch_line(r) for r in po.items],
			frappe.generate_hash(length=16),
		)["shipment"]
		fulfilment.update_shipment(ship, "Delivered")
		self.assertEqual(self.status(order), "Delivered")
		ret = self.request(order)
		self.through_receipt(ret)
		batch = frappe.get_all(
			"Stock Batch",
			filters={"product_variant": v, "supplier": sup},
			fields=["name", "warehouse", "returned_qty", "status"],
		)
		self.assertEqual(len(batch), 2)  # each eye's line was dispatched under its own lot
		for b in batch:
			self.assertEqual(frappe.db.get_value("Warehouse", b.warehouse, "warehouse_type"), "Quarantine")
			self.assertEqual((b.returned_qty, b.status), (1, "Quarantined"))
		res = returns.inspect(ret, [{"row": r.name, "accepted_qty": r.received_qty} for r in self.rows(ret)])
		self.assertEqual((res["restocked"], res["held"]), (0, 2))
		for b in batch:
			self.assertEqual(inventory.check_ledger(b.name), [])


# ---------------------------------------------------------------------- refunds
class TestRefunds(Phase11Case):
	def inspected(self):
		order, _ = self.delivered()
		ret = self.request(order)
		self.through_receipt(ret)
		returns.inspect(ret, [{"row": r.name, "accepted_qty": r.received_qty} for r in self.rows(ret)])
		return order, ret

	def test_refunds_never_exceed_what_was_paid(self):
		order, ret = self.inspected()
		payment = frappe.db.get_value(
			"Payment Record", {"sales_order": order}, ["name", "amount"], as_dict=True
		)
		with self.assertRaisesRegex(frappe.ValidationError, "refundable balance"):
			frappe.get_doc(
				{"doctype": "Refund Record", "sales_order": order, "payment_record": payment.name,
				 "amount": payment.amount + 1, "refund_method": "Bank Transfer"}
			).insert()  # fmt: skip
		first = returns.create_refund(ret, amount=100)["refund"]
		returns.process_refund(first, utr_reference="UTR1")
		self.assertEqual(frappe.db.get_value("Payment Record", payment.name, "status"), "Partially Refunded")
		self.assertEqual(frappe.db.get_value("Sales Order", order, "payment_status"), "Partially Refunded")
		self.assertEqual(self.status(order), "Returned")  # not all of the return is refunded yet
		frappe.db.set_value("Return Request", ret, "status", "Inspected")  # staff refunds the rest
		owed = flt(frappe.db.get_value("Return Request", ret, "refund_amount") - 100, 2)
		with self.assertRaisesRegex(frappe.ValidationError, "cannot exceed"):
			returns.create_refund(ret, amount=owed + 0.5)
		second = returns.create_refund(ret)["refund"]
		self.assertEqual(frappe.db.get_value("Refund Record", second, "amount"), owed)
		returns.process_refund(second, utr_reference="UTR2")
		self.assertEqual(self.status(order), "Refunded")
		self.assertLessEqual(returns.refunded_total({"payment_record": payment.name}), payment.amount)

	def test_failed_refund_can_be_retried(self):
		order, ret = self.inspected()
		r1 = returns.create_refund(ret)["refund"]
		returns.fail_refund(r1, "Bank account closed")
		self.assertEqual(frappe.db.get_value("Return Request", ret, "status"), "Inspected")
		with self.assertRaises(InvalidTransitionError):
			returns.process_refund(r1, utr_reference="X")
		r2 = returns.create_refund(ret)["refund"]  # the failed one does not count
		returns.process_refund(r2, utr_reference="UTR9")
		self.assertEqual(self.status(order), "Refunded")

	def test_cancelled_prepaid_order_gets_a_pending_refund(self):
		so = f.make_sales_order(customer=self.customer, variant=self.variant, qty=1, submit=True)
		frappe.db.set_value("Sales Order", so.name, "status", "Processing")
		pay = frappe.get_doc(
			{"doctype": "Payment Record", "sales_order": so.name, "customer": self.customer,
			 "amount": so.grand_total, "payment_method": "UPI", "gateway": "Manual"}
		).insert()  # fmt: skip
		pay.submit()
		frappe.db.set_value("Payment Record", pay.name, "status", "Captured")
		osm.transition(so.name, "Cancelled", source="Admin", reason="customer asked")
		refund = frappe.get_all(
			"Refund Record",
			filters={"sales_order": so.name},
			fields=["name", "amount", "status", "refund_method"],
		)
		self.assertEqual(len(refund), 1)
		self.assertEqual(
			(flt(refund[0].amount), refund[0].status, refund[0].refund_method),
			(flt(so.grand_total), "Pending", "Original Method"),
		)
		with self.assertRaisesRegex(frappe.ValidationError, "gateway refund id"):
			returns.process_refund(refund[0].name)
		returns.process_refund(refund[0].name, gateway_refund_id="rfnd_123")
		self.assertEqual(self.status(so.name), "Refunded")

	def test_roles(self):
		order, ret = self.inspected()
		refund = returns.create_refund(ret)["refund"]
		frappe.set_user(make_staff("Inventory Manager"))
		try:
			with self.assertRaises(frappe.PermissionError):
				admin_api.process_refund(refund, utr_reference="X")
			with self.assertRaises(frappe.PermissionError):
				admin_api.approve_return(ret)
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(make_staff("Finance"))
		try:
			admin_api.process_refund(refund, utr_reference="UTR77")
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self.status(order), "Refunded")


# ---------------------------------------------------------------------- customer API + tracking
class TestCustomerSide(Phase11Case):
	def test_customer_requests_a_return_and_sees_it(self):
		order, _ = self.delivered()
		line = self.lines(order)[0]
		user = frappe.db.get_value("Customer Profile", self.customer, "user")
		frappe.set_user(user)
		try:
			data = returns_api.create(
				order, [{"item": line.name, "qty": 1}], "Damaged in Transit", "Box crushed"
			)["data"]
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(data["status"], "Return Requested")
		self.assertEqual(len(data["returns"]), 1)
		r = data["returns"][0]
		self.assertEqual(
			(r["status"], r["reason"], r["items"][0]["qty"]), ("Requested", "Damaged in Transit", 1)
		)
		self.assertNotIn("inspection_notes", frappe.as_json(r))
		self.assertEqual(data["returnable"][line.name], 0)
		notifications.flush()
		self.assertEqual(self.mails[-1]["args"]["event"], "return_requested")
		other = f.make_customer()
		frappe.set_user(other.user)
		try:
			with self.assertRaises(frappe.DoesNotExistError):
				returns_api.create(order, [{"item": self.lines(order)[1].name, "qty": 1}], "Defective")
		finally:
			frappe.set_user("Administrator")

	def test_tracking_timeline_stays_in_time_order(self):
		stock(self.variant, qty=5)
		order = self.place((-2.0, -2.0, 1))
		fulfilment.route_order(order)
		ship = self.ship_own(self.fuls(order)[0].name)
		t0 = now_datetime()
		fulfilment.update_shipment(ship, "Out for Delivery", location="Chennai")
		# an older scan arrives late: recorded in place, status does not go back
		res = fulfilment.update_shipment(
			ship, "In Transit", location="Hub", event_time=add_to_date(t0, hours=-2)
		)
		self.assertTrue(res["late_event"])
		self.assertEqual(frappe.db.get_value("Shipment", ship, "status"), "Out for Delivery")
		fulfilment.update_shipment(ship, "Delivered")
		fulfilment.update_shipment(
			ship, "Out for Delivery", event_time=add_to_date(t0, hours=-1)
		)  # late again
		self.assertEqual(frappe.db.get_value("Shipment", ship, "status"), "Delivered")
		events = orders_api_get(order, self.customer)["shipments"][0]["events"]
		self.assertEqual(
			[e["status"] for e in events],
			["In Transit", "Out for Delivery", "Dispatched", "Out for Delivery", "Delivered"],
		)
		times = [frappe.utils.get_datetime(e["at"]) for e in events]
		self.assertEqual(times, sorted(times))
		self.assertEqual(events[-1]["status"], "Delivered")
		self.assertEqual(self.status(order), "Delivered")
		with self.assertRaises(InvalidTransitionError):
			fulfilment.update_shipment(ship, "In Transit")  # a new (not late) event after delivery
