"""Demo catalogue for local development and storefront work. NOT for production.

Run: bench --site lens.localhost execute lens_commerce.demo.seed_demo_catalog
Brands are fictional placeholders. Idempotent: existing demo products are left alone.
"""

import frappe
from frappe.utils import add_days, today

from lens_commerce.services.variant_generator import generate_variants

DEMO_BRANDS = [
	("Demo Aqua Optics", "India"),
	("Sample Vision Labs", "Ireland"),
	("Example Lens Co", "Japan"),
]

COLORS = {"Contact Lens": "#2563eb", "Lens Solution": "#0d9488"}

PRODUCTS = [
	{
		"product_name": "AquaDaily 1-Day (30 pack)",
		"brand": "Demo Aqua Optics",
		"category": "Daily Disposable",
		"lens_type": "Spherical",
		"replacement_schedule": "Daily",
		"pack_size": 30,
		"mrp": 1650,
		"selling_price": 1485,
		"sph": (-8.0, 4.0),
		"options": [("BC", "8.5"), ("DIA", "14.2")],
		"spec": {"material": "Etafilcon A", "water_content_pct": 58, "dk_t": 25.5, "uv_protection": 1},
		"featured": 1,
		"stock_sph": [-1.0, -1.5, -2.0, -2.5, -2.75, -3.0],
	},
	{
		"product_name": "AquaComfort Monthly (6 pack)",
		"brand": "Demo Aqua Optics",
		"category": "Monthly",
		"lens_type": "Spherical",
		"replacement_schedule": "Monthly",
		"pack_size": 6,
		"mrp": 2400,
		"selling_price": 2040,
		"sph": (-10.0, 6.0),
		"options": [("BC", "8.4"), ("BC", "8.8"), ("DIA", "14.0")],
		"spec": {"material": "Silicone Hydrogel", "water_content_pct": 48, "dk_t": 138, "uv_protection": 1},
		"featured": 1,
		"stock_sph": [-1.25, -2.25, -3.25],
	},
	{
		"product_name": "ClearAxis Toric Monthly (6 pack)",
		"brand": "Sample Vision Labs",
		"category": "Toric",
		"lens_type": "Toric",
		"replacement_schedule": "Monthly",
		"pack_size": 6,
		"mrp": 3600,
		"selling_price": 3240,
		"sph": (-4.0, -0.5),
		"options": [("BC", "8.6"), ("DIA", "14.5"), ("CYL", "-0.75"), ("CYL", "-1.25"), ("CYL", "-1.75")]
		+ [("AXIS", str(a)) for a in (10, 20, 90, 160, 170, 180)],
		"spec": {"material": "Senofilcon A", "water_content_pct": 38, "dk_t": 129},
		"supplier": True,
	},
	{
		"product_name": "FocusRange Multifocal (6 pack)",
		"brand": "Sample Vision Labs",
		"category": "Multifocal",
		"lens_type": "Multifocal",
		"replacement_schedule": "Monthly",
		"pack_size": 6,
		"mrp": 4200,
		"selling_price": 3990,
		"sph": (-3.0, 3.0),
		"options": [("BC", "8.6"), ("DIA", "14.2"), ("ADD", "1.25"), ("ADD", "2.00"), ("ADD", "2.50")],
		"spec": {"material": "Lotrafilcon B", "water_content_pct": 33, "dk_t": 138},
		"supplier": True,
	},
	{
		"product_name": "HueShift Colour Monthly (2 pack)",
		"brand": "Example Lens Co",
		"category": "Coloured",
		"lens_type": "Coloured",
		"replacement_schedule": "Monthly",
		"pack_size": 2,
		"mrp": 1800,
		"selling_price": 1440,
		"sph": (-3.0, -0.5),
		"options": [("BC", "8.6"), ("DIA", "14.2"), ("COLOR", "Hazel"), ("COLOR", "Grey"), ("COLOR", "Blue")],
		"spec": {"material": "Phemfilcon A", "water_content_pct": 55},
		"supplier": True,
	},
]

SOLUTION = {
	"product_name": "PureRinse Multipurpose Solution 360 ml",
	"brand": "Example Lens Co",
	"category": "Solutions & Care",
	"product_type": "Lens Solution",
	"pack_size": 360,
	"mrp": 650,
	"selling_price": 585,
}


def _placeholder_image(name: str, color: str) -> str:
	file_name = f"demo-{frappe.scrub(name)[:40]}.svg"
	existing = frappe.db.get_value("File", {"file_name": file_name, "is_private": 0}, "file_url")
	if existing:
		return existing
	label = frappe.utils.escape_html(name.split("(")[0].strip())
	svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="0 0 800 800">
<rect width="800" height="800" fill="#f8fafc"/>
<circle cx="400" cy="340" r="190" fill="none" stroke="{color}" stroke-width="18" opacity="0.85"/>
<circle cx="400" cy="340" r="120" fill="{color}" opacity="0.12"/>
<text x="400" y="640" font-family="Helvetica, Arial, sans-serif" font-size="40" text-anchor="middle" fill="#0f172a">{label}</text>
<text x="400" y="700" font-family="Helvetica, Arial, sans-serif" font-size="26" text-anchor="middle" fill="#64748b">Demo product image</text>
</svg>"""
	f = frappe.get_doc(
		{"doctype": "File", "file_name": file_name, "content": svg.encode(), "is_private": 0}
	).insert(ignore_permissions=True)
	return f.file_url


def _common(data: dict) -> dict:
	return {
		"doctype": "Product",
		"product_name": data["product_name"],
		"brand": data["brand"],
		"category": data["category"],
		"product_type": data.get("product_type", "Contact Lens"),
		"lens_type": data.get("lens_type"),
		"replacement_schedule": data.get("replacement_schedule"),
		"pack_size": data["pack_size"],
		"mrp": data["mrp"],
		"selling_price": data["selling_price"],
		"gst_rate": 5,
		"hsn_code": "90013000" if data.get("product_type", "Contact Lens") == "Contact Lens" else "33079090",
		"country_of_origin": frappe.db.get_value("Brand", data["brand"], "country_of_origin"),
		"manufacturer_name": f"{data['brand']} Manufacturing (Demo)",
		"manufacturer_address": "Demo Industrial Estate, Example City",
		"importer_name": "Lens Commerce Demo Imports Pvt Ltd",
		"importer_address": "Demo Address, Chennai, Tamil Nadu 600001",
		"device_license_no": "DEMO/MD/0000/0001",
		"short_description": f"{data.get('lens_type') or 'Care'} lenses — demo listing for development.",
		"description": "<p>Demo product used for storefront development. Not a real product.</p>",
		"is_featured": data.get("featured", 0),
		"images": [
			{
				"image": _placeholder_image(
					data["product_name"], COLORS[data.get("product_type", "Contact Lens")]
				),
				"alt_text": data["product_name"],
				"is_primary": 1,
			}
		],
	}


def _demo_supplier() -> str:
	code = "DEMO-SUP"
	name = frappe.db.get_value("Supplier", {"supplier_code": code}, "name")
	if name:
		return name
	return (
		frappe.get_doc(
			{
				"doctype": "Supplier",
				"supplier_name": "Demo Distribution Partners",
				"supplier_code": code,
				"email": "supplier@example.com",
				"medical_device_license_no": "DEMO/WHOLESALE/001",
				"license_valid_till": add_days(today(), 365),
				"supports_direct_shipping": 1,
				"default_lead_time_days": 4,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def _stock(product: str, sph_values: list[float], supplier: str):
	from lens_commerce.product_catalog.doctype.lens_power.lens_power import lens_power_name

	for sph in sph_values:
		for variant in frappe.get_all(
			"Product Variant", filters={"product": product, "sph": lens_power_name("SPH", sph)}, pluck="name"
		):
			if frappe.db.exists("Inventory", {"product_variant": variant, "warehouse": "Main Warehouse"}):
				continue
			_receive_demo_batch(variant, 12, supplier)


def _receive_demo_batch(variant: str, qty: int, supplier: str):
	from lens_commerce.services.allocation import receive

	receive(
		variant,
		qty,
		supplier,
		"Main Warehouse",
		f"DEMO-{frappe.generate_hash(length=8).upper()}",
		add_days(today(), -60),
		add_days(today(), 700),
		remarks="Demo stock",
	)


def backfill_demo_batches() -> dict:
	"""Older demo seeds wrote Inventory rows without Stock Batches, so nothing could be reserved.
	Create one batch per such row (quantities unchanged). Safe to re-run."""
	rows = frappe.db.sql(
		"""
		select inv.name, inv.product_variant, inv.warehouse, inv.available_qty
		from `tabInventory` inv
		where inv.available_qty > 0 and not exists (
			select 1 from `tabStock Batch` b
			where b.product_variant = inv.product_variant and b.warehouse = inv.warehouse
		)
		""",
		as_dict=True,
	)
	supplier = _demo_supplier()
	for row in rows:
		batch = frappe.get_doc(
			{
				"doctype": "Stock Batch",
				"batch_no": f"DEMO-{frappe.generate_hash(length=8).upper()}",
				"product_variant": row.product_variant,
				"supplier": supplier,
				"warehouse": row.warehouse,
				"manufacturing_date": add_days(today(), -60),
				"expiry_date": add_days(today(), 700),
				"received_qty": row.available_qty,
				"available_qty": row.available_qty,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Stock Movement",
				"movement_type": "Receipt",
				"product_variant": row.product_variant,
				"stock_batch": batch.name,
				"warehouse": row.warehouse,
				"qty": row.available_qty,
				"from_bucket": "External",
				"to_bucket": "Available",
				"remarks": "Demo stock backfill",
			}
		).insert(ignore_permissions=True)
	frappe.db.commit()
	return {"batches_created": len(rows)}


DEMO_FAQS = [
	(
		"Orders",
		"Do I need a prescription to order contact lenses?",
		"<p>Yes. Upload a valid contact lens prescription from your optometrist or ophthalmologist. Our optometrists verify it before your order ships.</p>",
	),
	(
		"Prescriptions",
		"Is my spectacle prescription valid for contact lenses?",
		"<p>No. Contact lens prescriptions include base curve and diameter, and powers above ±4.00 differ from spectacles. Please ask your eye care professional for a contact lens prescription.</p>",
	),
	(
		"Shipping",
		"How long does delivery take?",
		"<p>In-stock lenses usually arrive in 3 working days. Lenses sourced from our partners take a few days longer; the product page shows an estimate for your exact power.</p>",
	),
	(
		"Returns",
		"Can I return opened lenses?",
		"<p>For hygiene reasons we accept returns only of sealed, unopened boxes within the return window, or if we delivered the wrong product or power.</p>",
	),
	(
		"Payments",
		"Is Cash on Delivery available?",
		"<p>Yes, Cash on Delivery is available for eligible pincodes and order values.</p>",
	),
	(
		"Lens Care",
		"How should I store my lenses?",
		"<p>Always use fresh multipurpose solution, never water. Replace your lens case every three months.</p>",
	),
]


def seed_demo_content():
	"""Demo seller details and FAQs (dev only)."""
	if not frappe.conf.get("developer_mode"):
		frappe.throw("Demo content can only be seeded on a developer-mode site")
	settings = frappe.get_single("Lens Commerce Settings")
	if not settings.seller_legal_name:
		settings.update(
			{
				"seller_legal_name": "Lens Commerce Demo Private Limited",
				"seller_gstin": "33AAACL1234D1ZA",
				"seller_state": "Tamil Nadu",
				"seller_address": "Demo Address, 1 Example Road, Chennai, Tamil Nadu 600001",
				"seller_medical_device_license_no": "DEMO/TN/MD-SALE/0001",
				"grievance_officer_name": "Demo Grievance Officer",
				"grievance_officer_email": "grievance@example.com",
				"grievance_officer_phone": "+91 90000 00000",
			}
		)
		settings.save(ignore_permissions=True)
	for i, (category, question, answer) in enumerate(DEMO_FAQS, start=1):
		if not frappe.db.exists("FAQ", {"question": question}):
			frappe.get_doc(
				{
					"doctype": "FAQ",
					"question": question,
					"answer": answer,
					"category": category,
					"sort_order": i,
				}
			).insert(ignore_permissions=True)
	frappe.db.commit()


def seed_demo_catalog():
	if not frappe.conf.get("developer_mode"):
		frappe.throw("Demo catalogue can only be seeded on a developer-mode site")
	seed_demo_content()
	for brand, country in DEMO_BRANDS:
		if not frappe.db.exists("Brand", brand):
			frappe.get_doc(
				{
					"doctype": "Brand",
					"brand_name": brand,
					"country_of_origin": country,
					"description": "Demo brand",
				}
			).insert(ignore_permissions=True)
	supplier = _demo_supplier()
	created = []
	for data in PRODUCTS:
		if frappe.db.exists("Product", {"product_name": data["product_name"]}):
			continue
		product = frappe.get_doc(_common(data)).insert(ignore_permissions=True)
		spec = frappe.get_doc(
			{
				"doctype": "Lens Specification",
				"product": product.name,
				"sph_min": data["sph"][0],
				"sph_max": data["sph"][1],
				"sph_step": 0.25,
				"sph_step_change_at": 6,
				"wear_modality": "Daily Wear",
				"parameter_options": [{"parameter": p, "value": v} for p, v in data["options"]],
				**data["spec"],
			}
		).insert(ignore_permissions=True)
		generate_variants(spec.name)
		if data.get("stock_sph"):
			_stock(product.name, data["stock_sph"], supplier)
		if data.get("supplier"):
			frappe.get_doc(
				{
					"doctype": "Supplier Product",
					"supplier": supplier,
					"product": product.name,
					"cost_price": round(data["selling_price"] * 0.6),
					"lead_time_days": 4,
					"availability_status": "In Stock",
					"supports_direct_ship": 1,
				}
			).insert(ignore_permissions=True)
		product.reload()
		product.is_published = 1
		product.save(ignore_permissions=True)
		created.append(product.product_name)
	if not frappe.db.exists("Product", {"product_name": SOLUTION["product_name"]}):
		product = frappe.get_doc(_common(SOLUTION)).insert(ignore_permissions=True)
		product.reload()
		product.is_published = 1
		product.save(ignore_permissions=True)
		variant = frappe.db.get_value("Product Variant", {"product": product.name}, "name")
		_receive_demo_batch(variant, 40, supplier)
		created.append(product.product_name)
	frappe.db.commit()
	return {"created": created}
