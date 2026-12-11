"""Phase 2: DocType validation rules."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_years, today

from lens_commerce.install import lens_power_seed_values
from lens_commerce.tests import factories as f


class TestCatalog(IntegrationTestCase):
	def test_lens_power_naming_and_steps(self):
		self.assertTrue(frappe.db.exists("Lens Power", "SPH -2.75"))
		self.assertTrue(frappe.db.exists("Lens Power", "ADD +1.25"))
		self.assertTrue(frappe.db.exists("Lens Power", "SPH 0.00"))
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Lens Power", "power_type": "SPH", "value": -2.3}).insert()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Lens Power", "power_type": "CYL", "value": 0.5}).insert()

	def test_power_seed_steps(self):
		sph = lens_power_seed_values()["SPH"]
		self.assertIn(-6.0, sph)
		self.assertIn(-5.75, sph)
		self.assertNotIn(-6.25, sph)  # 0.50 steps beyond -6.00
		self.assertIn(-6.5, sph)
		self.assertEqual((sph[0], sph[-1]), (-20.0, 10.0))

	def test_product_price_and_tax_rules(self):
		with self.assertRaises(frappe.ValidationError):
			f.make_product(selling_price=2500)  # above MRP
		with self.assertRaises(frappe.ValidationError):
			f.make_product(gst_rate=7)
		with self.assertRaises(frappe.ValidationError):
			f.make_product(hsn_code="12AB")
		with self.assertRaises(frappe.ValidationError):
			f.make_product(category="All Categories")  # group category

	def test_product_slug_unique(self):
		a = f.make_product(product_name="Same Name Lens", slug="")
		b = f.make_product(product_name="Same Name Lens", slug="")
		self.assertEqual(a.slug, "same-name-lens")
		self.assertNotEqual(a.slug, b.slug)

	def test_publish_guard(self):
		product = f.make_product()
		product.is_published = 1
		with self.assertRaises(frappe.ValidationError):
			product.save()  # no images, spec, variant or licence

	def test_spec_sph_values_step_change(self):
		product = f.make_product()
		spec = f.make_spec(product.name, sph_min=-8, sph_max=-5)
		self.assertEqual(spec.sph_values(), [-8.0, -7.5, -7.0, -6.5, -6.0, -5.75, -5.5, -5.25, -5.0])

	def test_variant_rules(self):
		product = f.make_lens_product()
		variant = f.make_variant(product.name)
		self.assertTrue(variant.sku.startswith(product.name))
		with self.assertRaises(frappe.DuplicateEntryError):
			f.make_variant(product.name)  # same parameters
		with self.assertRaises(frappe.ValidationError):
			f.make_variant(product.name, sph=-10.0)  # outside -6..+4
		with self.assertRaises(frappe.ValidationError):
			f.make_variant(product.name, sph=-1.0, bc=8.4)  # BC not offered
		with self.assertRaises(frappe.ValidationError):
			f.make_variant(product.name, sph=-1.0, cyl=f.power("CYL", -0.75), axis=180)  # spherical with CYL

	def test_toric_variant_needs_cyl_axis(self):
		product = f.make_lens_product(
			lens_type="Toric",
			options=[
				("BC", "8.6"),
				("DIA", "14.5"),
				("CYL", "-0.75"),
				("CYL", "-1.25"),
				("AXIS", "90"),
				("AXIS", "180"),
			],
		)
		with self.assertRaises(frappe.ValidationError):
			f.make_variant(product.name, dia=14.5)
		ok = f.make_variant(product.name, dia=14.5, cyl=f.power("CYL", -1.25), axis=90)
		self.assertIn("C-1.25", ok.sku)
		with self.assertRaises(frappe.ValidationError):
			f.make_variant(product.name, sph=-1.0, dia=14.5, cyl=f.power("CYL", -1.25), axis=45)

	def test_review_rating_range(self):
		product = f.make_product()
		customer = f.make_customer()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{"doctype": "Review", "product": product.name, "customer": customer.name, "rating": 6}
			).insert()

	def test_coupon_rules(self):
		base = {"doctype": "Coupon", "valid_from": today(), "valid_to": add_days(today(), 10)}
		coupon = frappe.get_doc(
			{**base, "code": f.uid("sv")[:10].lower(), "discount_type": "Percentage", "discount_value": 10}
		).insert()
		self.assertEqual(coupon.code, coupon.code.upper())
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{**base, "code": f.uid("X")[:10], "discount_type": "Percentage", "discount_value": 120}
			).insert()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{**base, "code": "A B", "discount_type": "Fixed Amount", "discount_value": 100}
			).insert()


class TestAccounts(IntegrationTestCase):
	def test_customer_mobile_normalised(self):
		customer = f.make_customer(mobile="+91 98400 " + f.random_mobile()[-5:])
		self.assertEqual(len(customer.mobile), 10)

	def test_underage_customer_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			f.make_customer(date_of_birth=add_years(today(), -16))

	def test_address_validation(self):
		customer = f.make_customer()
		with self.assertRaises(frappe.ValidationError):
			f.make_address(customer.name, pincode="012345")
		with self.assertRaises(frappe.ValidationError):
			f.make_address(customer.name, gstin="27AAPFU0939F1ZV")  # Maharashtra GSTIN, Tamil Nadu address

	def test_single_default_address(self):
		customer = f.make_customer()
		a = f.make_address(customer.name, is_default=1)
		f.make_address(customer.name, is_default=1)
		self.assertEqual(frappe.db.get_value("Customer Address", a.name, "is_default"), 0)

	def test_default_address_must_belong_to_customer(self):
		c1, c2 = f.make_customer(), f.make_customer()
		addr = f.make_address(c2.name)
		c1.default_shipping_address = addr.name
		with self.assertRaises(frappe.ValidationError):
			c1.save()


class TestInventory(IntegrationTestCase):
	def test_batch_dates_and_uniqueness(self):
		product = f.make_lens_product()
		variant = f.make_variant(product.name)
		with self.assertRaises(frappe.ValidationError):
			f.make_batch(
				variant.name, manufacturing_date=add_days(today(), -10), expiry_date=add_days(today(), -20)
			)
		batch = f.make_batch(variant.name)
		self.assertEqual(batch.status, "Active")
		with self.assertRaises(frappe.DuplicateEntryError):
			f.make_batch(variant.name, batch_no=batch.batch_no, supplier=batch.supplier)

	def test_batch_quantities_ledger_only(self):
		product = f.make_lens_product()
		batch = f.make_batch(f.make_variant(product.name).name, qty=10)
		batch.available_qty = 5
		with self.assertRaises(frappe.ValidationError):
			batch.save()
		batch.reload()
		batch.flags.from_stock_ledger = True
		batch.available_qty, batch.reserved_qty = 8, 2
		batch.save()
		self.assertEqual(batch.reserved_qty, 2)

	def test_batch_allocatable_respects_shelf_life(self):
		product = f.make_lens_product()
		variant = f.make_variant(product.name).name
		short = f.make_batch(variant, expiry_days=60)
		self.assertEqual(short.status, "Near Expiry")
		self.assertFalse(short.is_allocatable(min_shelf_life_days=180))
		self.assertTrue(f.make_batch(variant, expiry_days=400).is_allocatable(min_shelf_life_days=180))

	def test_stock_movement_immutable(self):
		product = f.make_lens_product()
		variant = f.make_variant(product.name)
		batch = f.make_batch(variant.name)
		sm = frappe.get_doc(
			{
				"doctype": "Stock Movement",
				"movement_type": "Receipt",
				"qty": 10,
				"from_bucket": "External",
				"to_bucket": "Available",
				"product_variant": variant.name,
				"stock_batch": batch.name,
				"warehouse": "Main Warehouse",
			}
		).insert()
		sm.remarks = "edited"
		with self.assertRaises(frappe.ValidationError):
			sm.save()
		with self.assertRaises(frappe.ValidationError):
			sm.delete()


class TestPrescription(IntegrationTestCase):
	def rx(self, **kw):
		return frappe.get_doc(
			{
				"doctype": "Prescription",
				"customer": f.make_customer().name,
				"patient_name": "Test Patient",
				"prescription_date": add_days(today(), -10),
				"od_sph": -2.75,
				"os_sph": -3.0,
				**kw,
			}
		)

	def test_valid_prescription_gets_expiry(self):
		rx = self.rx().insert()
		self.assertTrue(rx.expiry_date)
		self.assertEqual(rx.status, "Draft")

	def test_cyl_requires_axis_and_quarter_steps(self):
		with self.assertRaises(frappe.ValidationError):
			self.rx(od_cyl=-0.75).insert()
		with self.assertRaises(frappe.ValidationError):
			self.rx(od_sph=-2.3).insert()
		with self.assertRaises(frappe.ValidationError):
			self.rx(prescription_date=add_days(today(), 2)).insert()

	def test_approved_prescription_locked(self):
		rx = self.rx().insert()
		rx.db_set("status", "Approved")
		rx.reload()
		rx.od_sph = -3.25
		with self.assertRaises(frappe.ValidationError):
			rx.save()

	def test_rx_file_must_be_private(self):
		with self.assertRaises(frappe.ValidationError):
			self.rx(prescription_file="/files/rx.pdf").insert()


class TestOrders(IntegrationTestCase):
	def test_order_priced_server_side_with_inclusive_gst(self):
		so = f.make_sales_order(qty=2)
		item = so.items[0]
		self.assertEqual(item.unit_price, 1800)
		self.assertEqual(item.amount, 3600)
		self.assertAlmostEqual(item.taxable_value + item.tax_amount, 3600, places=2)
		self.assertAlmostEqual(item.taxable_value, 3428.57, places=2)
		self.assertIn("Chennai", so.shipping_address_snapshot)
		self.assertEqual(so.place_of_supply_state, "Tamil Nadu")

	def test_status_only_via_transition(self):
		so = f.make_sales_order()
		so.status = "Shipped"
		with self.assertRaises(frappe.ValidationError):
			so.save()

	def test_lens_line_needs_eye(self):
		with self.assertRaises(frappe.ValidationError):
			f.make_sales_order(eye="N/A")

	def test_address_of_other_customer_rejected(self):
		so = f.make_sales_order()
		so.shipping_address = f.make_address(f.make_customer().name).name
		with self.assertRaises(frappe.ValidationError):
			so.save()

	def test_single_active_cart(self):
		customer = f.make_customer().name
		frappe.get_doc({"doctype": "Shopping Cart", "customer": customer}).insert()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc({"doctype": "Shopping Cart", "customer": customer}).insert()


class TestPurchasingFulfilment(IntegrationTestCase):
	def po(self, supplier, **kw):
		product = f.make_lens_product()
		variant = f.make_variant(product.name)
		return frappe.get_doc(
			{
				"doctype": "Purchase Order",
				"supplier": supplier,
				"po_type": "Stock Replenishment",
				"ship_to_type": "Warehouse",
				"ship_to_warehouse": "Main Warehouse",
				"items": [{"product_variant": variant.name, "qty": 10, "unit_cost": 900}],
				**kw,
			}
		)

	def test_po_totals_and_lifecycle(self):
		po = self.po(f.make_supplier().name).insert()
		self.assertEqual(po.total_cost, 9000)
		po.submit()
		self.assertEqual(po.status, "Sent")
		po.cancel()
		self.assertEqual(po.status, "Cancelled")

	def test_po_blocked_for_expired_licence(self):
		supplier = f.make_supplier()
		supplier.db_set("license_valid_till", add_days(today(), -1))
		frappe.clear_document_cache("Supplier", supplier.name)
		with self.assertRaises(frappe.ValidationError):
			self.po(supplier.name).insert()

	def test_drop_ship_rules(self):
		so = f.make_sales_order()
		with self.assertRaises(frappe.ValidationError):
			# drop ship must ship to customer
			self.po(f.make_supplier(direct=True).name, po_type="Drop Ship", sales_order=so.name).insert()
		with self.assertRaises(frappe.ValidationError):
			# supplier without direct shipping
			self.po(
				f.make_supplier().name, po_type="Drop Ship", sales_order=so.name, ship_to_type="Customer"
			).insert()
		po = self.po(
			f.make_supplier(direct=True).name,
			po_type="Drop Ship",
			sales_order=so.name,
			ship_to_type="Customer",
		).insert()
		self.assertIn("Chennai", po.ship_to_address_snapshot)

	def test_po_confirmed_qty_bounds(self):
		po = self.po(f.make_supplier().name)
		po.items[0].confirmed_qty = 11
		with self.assertRaises(frappe.ValidationError):
			po.insert()

	def test_fulfilment_cannot_over_allocate(self):
		so = f.make_sales_order(qty=2)
		item = so.items[0]

		def fulfil(qty):
			return frappe.get_doc(
				{
					"doctype": "Fulfilment",
					"sales_order": so.name,
					"source_type": "Own Stock",
					"fulfilment_method": "From Stock",
					"warehouse": "Main Warehouse",
					"items": [
						{"sales_order_item": item.name, "product_variant": item.product_variant, "qty": qty}
					],
				}
			).insert()

		fulfil(1)
		fulfil(1)
		with self.assertRaises(frappe.ValidationError):
			fulfil(1)

	def test_fulfilment_method_matches_source(self):
		so = f.make_sales_order()
		item = so.items[0]
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(
				{
					"doctype": "Fulfilment",
					"sales_order": so.name,
					"source_type": "Supplier",
					"supplier": f.make_supplier().name,  # no direct shipping
					"fulfilment_method": "Direct Supplier Ship",
					"items": [
						{"sales_order_item": item.name, "product_variant": item.product_variant, "qty": 1}
					],
				}
			).insert()


class TestSellerDetailsOptional(IntegrationTestCase):
	def test_settings_save_without_gstin_or_licence(self):
		s = frappe.get_single("Lens Commerce Settings")
		before = (s.seller_gstin, s.seller_medical_device_license_no)
		s.seller_gstin = None
		s.seller_medical_device_license_no = None
		s.save()
		self.assertFalse(frappe.db.get_single_value("Lens Commerce Settings", "seller_gstin"))
		s.seller_gstin = "33AAACL1234D1ZB"  # bad checksum: still validated when given
		with self.assertRaises(frappe.ValidationError):
			s.save()
		s.reload()
		s.seller_gstin, s.seller_medical_device_license_no = before
		s.save()
