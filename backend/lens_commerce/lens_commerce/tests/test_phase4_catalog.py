"""Phase 4: variant generator, catalogue queries, reviews, wishlist, storefront revalidation."""

from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from lens_commerce.api.v1 import catalog as catalog_api
from lens_commerce.api.v1 import reviews as reviews_api
from lens_commerce.api.v1 import wishlist as wishlist_api
from lens_commerce.services import catalog, variant_generator
from lens_commerce.tests import factories as f


def published_lens(
	brand,
	lens_type="Spherical",
	price=1800,
	mrp=2000,
	category="Monthly",
	sph=(-3.0, -1.0),
	options=None,
	publish=True,
	name=None,
):
	product = f.make_product(
		lens_type=lens_type,
		brand=brand,
		category=category,
		selling_price=price,
		mrp=mrp,
		product_name=name or f"Lens {f.uid()}",
		images=[{"image": "/files/test-lens.jpg"}],
		device_license_no="IMP/MD/2026/000123",
		manufacturer_name="Test Optics Ltd",
	)
	spec = f.make_spec(product.name, sph_min=sph[0], sph_max=sph[1], options=options)
	variant_generator.generate_variants(spec.name)
	product.reload()
	if publish:
		product.is_published = 1
		product.save()
	return product


def variant_for(product, sph, bc=8.6, dia=14.2):
	return frappe.db.get_value(
		"Product Variant",
		{"product": product, "sph": f.power("SPH", sph), "base_curve": bc, "diameter": dia},
		"name",
	)


def add_stock(variant, qty=5):
	frappe.get_doc(
		{
			"doctype": "Inventory",
			"product_variant": variant,
			"warehouse": "Main Warehouse",
			"available_qty": qty,
		}
	).insert()


class TestVariantGenerator(IntegrationTestCase):
	def test_spherical_generation_is_idempotent(self):
		product = f.make_product()
		spec = f.make_spec(product.name, sph_min=-2.0, sph_max=-1.0)
		self.assertEqual(
			variant_generator.generate_variants(spec.name), {"created": 5, "skipped": 0, "total": 5}
		)
		self.assertEqual(
			variant_generator.generate_variants(spec.name), {"created": 0, "skipped": 5, "total": 5}
		)

	def test_toric_matrix(self):
		product = f.make_product(lens_type="Toric")
		spec = f.make_spec(
			product.name,
			sph_min=-1.5,
			sph_max=-1.0,
			options=[
				("BC", "8.6"),
				("DIA", "14.5"),
				("CYL", "-0.75"),
				("CYL", "-1.25"),
				("AXIS", "90"),
				("AXIS", "180"),
			],
		)
		self.assertEqual(variant_generator.generate_variants(spec.name)["created"], 12)

	def test_multifocal_needs_numeric_add(self):
		product = f.make_product(lens_type="Multifocal")
		with self.assertRaises(frappe.ValidationError):
			f.make_spec(product.name, options=[("BC", "8.6"), ("DIA", "14.2"), ("ADD", "HIGH")])
		spec = f.make_spec(
			product.name,
			sph_min=-1.0,
			sph_max=-1.0,
			options=[("BC", "8.6"), ("DIA", "14.2"), ("ADD", "1.25")],
		)
		variant_generator.generate_variants(spec.name)
		self.assertTrue(
			frappe.db.exists("Product Variant", {"product": product.name, "add_power": "ADD +1.25"})
		)

	def test_combination_limit(self):
		product = f.make_product(lens_type="Toric")
		options = [("BC", "8.6"), ("DIA", "14.5")]
		options += [("CYL", f"{-0.25 * i:.2f}") for i in range(1, 25)]
		options += [("AXIS", str(a)) for a in range(10, 181, 10)]
		spec = f.make_spec(product.name, sph_min=-12.0, sph_max=8.0, options=options)
		with self.assertRaises(frappe.ValidationError):
			variant_generator.generate_variants(spec.name)

	def test_non_lens_product_gets_default_variant(self):
		solution = f.make_product(product_type="Lens Solution", category="Solutions & Care", pack_size=360)
		self.assertEqual(frappe.db.count("Product Variant", {"product": solution.name}), 1)

	def test_product_images_must_be_public(self):
		with self.assertRaises(frappe.ValidationError):
			f.make_product(images=[{"image": "/private/files/secret.jpg"}])


class TestCatalogQueries(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.brand_a = f.make_brand()
		cls.brand_b = f.make_brand()
		cls.token = f.uid("Zq").lower()
		cls.p1 = published_lens(cls.brand_a.name, price=1800, sph=(-6.0, 4.0), name=f"Aqua {cls.token}")
		cls.p2 = published_lens(
			cls.brand_a.name,
			lens_type="Toric",
			price=2500,
			mrp=2600,
			category="Toric",
			sph=(-1.5, -1.0),
			options=[("BC", "8.7"), ("DIA", "14.5"), ("CYL", "-0.75"), ("AXIS", "180")],
		)
		cls.p3 = published_lens(
			cls.brand_b.name, price=900, mrp=1000, category="Daily Disposable", sph=(-3.0, -1.0)
		)
		cls.p4 = published_lens(cls.brand_a.name, publish=False)
		add_stock(variant_for(cls.p1.name, -2.75))
		cls.supplier = f.make_supplier(default_lead_time_days=4)
		frappe.get_doc(
			{
				"doctype": "Supplier Product",
				"supplier": cls.supplier.name,
				"product": cls.p3.name,
				"cost_price": 500,
				"lead_time_days": 4,
				"availability_status": "In Stock",
			}
		).insert()
		cls.both = f"{cls.brand_a.slug},{cls.brand_b.slug}"

	def names(self, **filters):
		items, total = catalog.list_products(catalog.parse_query(**filters), 1, 60)
		self.assertEqual(total, len(items))
		return [i["id"] for i in items]

	def test_brand_filter_excludes_unpublished(self):
		self.assertEqual(set(self.names(brand=self.brand_a.slug)), {self.p1.name, self.p2.name})

	def test_attribute_filters(self):
		self.assertEqual(self.names(brand=self.both, lens_type="Toric"), [self.p2.name])
		self.assertEqual(set(self.names(brand=self.both, price_max=2000)), {self.p1.name, self.p3.name})
		self.assertEqual(set(self.names(brand=self.both, sph=-2.75)), {self.p1.name, self.p3.name})
		self.assertEqual(self.names(brand=self.both, bc="8.7"), [self.p2.name])
		self.assertEqual(self.names(brand=self.both, category="toric"), [self.p2.name])
		self.assertEqual(len(self.names(brand=self.both, category="all-categories")), 3)
		self.assertEqual(self.names(q=self.token), [self.p1.name])

	def test_in_stock_own_or_supplier(self):
		self.assertEqual(set(self.names(brand=self.both, in_stock=1)), {self.p1.name, self.p3.name})

	def test_expired_supplier_licence_removes_availability(self):
		frappe.db.set_value("Supplier", self.supplier.name, "license_valid_till", add_days(today(), -1))
		try:
			self.assertEqual(self.names(brand=self.both, in_stock=1), [self.p1.name])
		finally:
			frappe.db.set_value("Supplier", self.supplier.name, "license_valid_till", add_days(today(), 365))

	def test_sorting(self):
		self.assertEqual(
			self.names(brand=self.both, sort="price_asc"), [self.p3.name, self.p1.name, self.p2.name]
		)
		with self.assertRaises(frappe.ValidationError):
			catalog.parse_query(sort="name; drop table x")

	def test_api_envelope_and_pagination(self):
		out = catalog_api.list_products(page=1, page_size=2, brand=self.both, sort="price_asc")
		self.assertEqual(out["meta"], {"page": 1, "page_size": 2, "total": 3})
		card = out["data"][0]
		self.assertEqual(card["discount_pct"], 10)
		self.assertEqual(card["brand"]["slug"], self.brand_b.slug)
		self.assertEqual(card["image"], "/files/test-lens.jpg")

	def test_facets_exclude_own_filter(self):
		facets = catalog.get_facets(catalog.parse_query(brand=self.brand_a.slug))
		brand_counts = {b.value: b.count for b in facets["brands"]}
		self.assertEqual(brand_counts.get(self.brand_a.slug), 2)
		self.assertEqual(brand_counts.get(self.brand_b.slug), 1)  # still offered while A is selected
		self.assertEqual({r.value: r.count for r in facets["lens_types"]}, {"Spherical": 1, "Toric": 1})
		self.assertEqual(facets["in_stock"], 1)
		self.assertIn(8.7, [r["value"] for r in facets["base_curves"]])

	def test_product_detail(self):
		detail = catalog.get_product_detail(self.p1.slug)
		self.assertTrue(detail["in_stock"])
		self.assertIn(-2.75, [o["value"] for o in detail["options"]["sph"]])
		self.assertNotIn(0.0, [o["value"] for o in detail["options"]["sph"]])  # include_plano off
		self.assertEqual(detail["options"]["base_curve"], [8.6])
		self.assertEqual(detail["declarations"]["device_license_no"], "IMP/MD/2026/000123")
		self.assertEqual(detail["declarations"]["net_quantity"], "6 lenses")
		self.assertIn(self.p2.name, [r["id"] for r in detail["related"]])
		with self.assertRaises(frappe.DoesNotExistError):
			catalog.get_product_detail(self.p4.slug)

	def test_resolve_variant(self):
		offer = catalog_api.resolve_variant(self.p1.slug, sph=-2.75, bc=8.6, dia=14.2)["data"]
		self.assertTrue(offer["in_stock"])
		self.assertEqual((offer["price"], offer["eta_days"]), (1800, catalog.OWN_STOCK_DELIVERY_DAYS))
		no_stock = catalog.resolve_variant(self.p1.slug, sph=-1.0, bc=8.6, dia=14.2)
		self.assertFalse(no_stock["in_stock"])
		self.assertIsNone(no_stock["eta_days"])
		via_supplier = catalog.resolve_variant(self.p3.slug, sph=-2.0, bc=8.6, dia=14.2)
		self.assertEqual(via_supplier["eta_days"], 4 + catalog.SUPPLIER_SHIPPING_DAYS)
		toric = catalog.resolve_variant(self.p2.slug, sph=-1.25, cyl=-0.75, axis=180, bc=8.7, dia=14.5)
		self.assertTrue(toric["variant"])
		with self.assertRaises(frappe.DoesNotExistError):
			catalog.resolve_variant(self.p2.slug, sph=-1.25, bc=8.7, dia=14.5)  # missing CYL/AXIS
		with self.assertRaises(frappe.DoesNotExistError):
			catalog.resolve_variant(self.p1.slug, sph=-12.0, bc=8.6, dia=14.2)

	def test_brands_categories_search_home(self):
		brands = {b.slug: b.product_count for b in catalog.list_brands()}
		self.assertEqual(brands[self.brand_a.slug], 2)
		tree = catalog.category_tree()
		root = next(n for n in tree if n["slug"] == "all-categories")
		self.assertIn("toric", [c["slug"] for c in root["children"]])
		self.assertEqual(catalog.search_suggest(self.token)["products"][0]["slug"], self.p1.slug)
		self.assertEqual(catalog.search_suggest("a")["products"], [])
		self.assertIn("featured", catalog.home())


class TestReviewsAndWishlist(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def delivered_order(self, customer, product):
		variant = frappe.get_all("Product Variant", filters={"product": product.name}, pluck="name", limit=1)[
			0
		]
		so = f.make_sales_order(customer=customer, variant=variant, submit=True)
		so.db_set("status", "Delivered")
		return so

	def test_review_requires_delivered_purchase(self):
		product = published_lens(f.make_brand().name)
		customer = f.make_customer(full_name="Kavya Subramanian")
		frappe.set_user(customer.user)
		with self.assertRaises(frappe.PermissionError):
			reviews_api.create_review(product.slug, 5, "Great", "Very comfortable")
		frappe.set_user("Administrator")
		self.delivered_order(customer.name, product)
		frappe.set_user(customer.user)
		out = reviews_api.create_review(product.slug, 4, "<b>Comfy</b>", "Good for long days")["data"]
		self.assertEqual(out["status"], "Pending")
		with self.assertRaises(frappe.DuplicateEntryError):
			reviews_api.create_review(product.slug, 5)
		frappe.set_user("Administrator")
		self.assertEqual(reviews_api.list_reviews(product.slug)["data"], [])  # moderation first
		review = frappe.get_doc("Review", out["id"])
		self.assertEqual(review.title, "&lt;b&gt;Comfy&lt;/b&gt;")
		review.status = "Approved"
		review.save()
		listed = reviews_api.list_reviews(product.slug)
		self.assertEqual(listed["data"][0]["author"], "Kavya S.")
		self.assertTrue(listed["data"][0]["verified_purchase"])
		self.assertEqual(listed["meta"]["distribution"]["4"], 1)
		self.assertEqual(frappe.db.get_value("Product", product.name, "review_count"), 1)

	def test_wishlist(self):
		product = published_lens(f.make_brand().name)
		customer = f.make_customer()
		frappe.set_user(customer.user)
		wishlist_api.add(product.slug)
		wishlist_api.add(product.slug)  # idempotent
		items = wishlist_api.get()["data"]
		self.assertEqual([i["slug"] for i in items], [product.slug])
		wishlist_api.remove(product.slug)
		self.assertEqual(wishlist_api.get()["data"], [])


class TestRevalidation(IntegrationTestCase):
	def test_catalog_change_enqueues_revalidation(self):
		product = f.make_product()
		frappe.db.set_single_value(
			"Lens Commerce Settings", "storefront_revalidate_url", "http://localhost:3000/api/revalidate"
		)
		frappe.clear_document_cache("Lens Commerce Settings", "Lens Commerce Settings")
		frappe.flags.lens_test_revalidate = True
		try:
			with patch("lens_commerce.services.storefront.frappe.enqueue") as enqueue:
				product.short_description = "Updated"
				product.save()
			tags = enqueue.call_args.kwargs["tags"]
			self.assertEqual(tags, ["products", f"product:{product.slug}"])
		finally:
			frappe.flags.lens_test_revalidate = False
			frappe.db.set_single_value("Lens Commerce Settings", "storefront_revalidate_url", None)
			frappe.clear_document_cache("Lens Commerce Settings", "Lens Commerce Settings")
