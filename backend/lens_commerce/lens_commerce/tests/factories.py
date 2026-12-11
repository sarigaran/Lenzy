"""Test data builders. Every builder creates uniquely-named records so tests can share a transaction."""

import frappe
from frappe.utils import add_days, add_years, today

from lens_commerce.product_catalog.doctype.lens_power.lens_power import lens_power_name


def uid(prefix: str = "") -> str:
	return f"{prefix}{frappe.generate_hash(length=8)}".upper()


def power(power_type: str, value: float) -> str:
	return lens_power_name(power_type, value)


def make_brand(**kw):
	return frappe.get_doc({"doctype": "Brand", "brand_name": f"Brand {uid()}", **kw}).insert()


def make_product(lens_type="Spherical", **kw):
	data = {
		"doctype": "Product",
		"product_name": f"Test Lens {uid()}",
		"brand": kw.pop("brand", None) or make_brand().name,
		"category": "Monthly",
		"product_type": "Contact Lens",
		"lens_type": lens_type,
		"replacement_schedule": "Monthly",
		"pack_size": 6,
		"mrp": 2000,
		"selling_price": 1800,
		"gst_rate": 5,
		"hsn_code": "90013000",
		"country_of_origin": "Ireland",
	}
	data.update(kw)
	return frappe.get_doc(data).insert()


def make_spec(product, sph_min=-6.0, sph_max=4.0, options=None, **kw):
	options = options or [("BC", "8.6"), ("DIA", "14.2")]
	return frappe.get_doc(
		{
			"doctype": "Lens Specification",
			"product": product,
			"sph_min": sph_min,
			"sph_max": sph_max,
			"sph_step": 0.25,
			"sph_step_change_at": 6,
			"parameter_options": [{"parameter": p, "value": v} for p, v in options],
			**kw,
		}
	).insert()


def make_lens_product(lens_type="Spherical", options=None, **kw):
	product = make_product(lens_type=lens_type, **kw)
	make_spec(product.name, options=options)
	product.reload()
	return product


def make_variant(product, sph=-2.75, bc=8.6, dia=14.2, **kw):
	return frappe.get_doc(
		{
			"doctype": "Product Variant",
			"product": product,
			"sph": power("SPH", sph) if sph is not None else None,
			"base_curve": bc,
			"diameter": dia,
			**kw,
		}
	).insert()


def make_user(email=None):
	email = email or f"{uid('cust').lower()}@example.com"
	return frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": "Test",
			"user_type": "Website User",
			"send_welcome_email": 0,
		}
	).insert(ignore_permissions=True)


def random_mobile() -> str:
	return "9" + str(int(frappe.generate_hash(length=12), 16))[-9:].rjust(9, "0")


def make_customer(**kw):
	user = make_user()
	return frappe.get_doc(
		{
			"doctype": "Customer Profile",
			"user": user.name,
			"full_name": "Test Customer",
			"mobile": random_mobile(),
			"date_of_birth": add_years(today(), -30),
			"privacy_consent_version": "v1",
			"privacy_consent_at": frappe.utils.now_datetime(),
			**kw,
		}
	).insert()


def make_address(customer, **kw):
	return frappe.get_doc(
		{
			"doctype": "Customer Address",
			"customer": customer,
			"full_name": "Test Customer",
			"phone": "9876543210",
			"address_line1": "12 Anna Salai",
			"city": "Chennai",
			"state": "Tamil Nadu",
			"pincode": "600002",
			**kw,
		}
	).insert()


def make_supplier(direct=False, **kw):
	return frappe.get_doc(
		{
			"doctype": "Supplier",
			"supplier_name": f"Supplier {uid()}",
			"supplier_code": uid("S"),
			"email": f"{uid('sup').lower()}@example.com",
			"medical_device_license_no": uid("MD"),
			"license_valid_till": add_days(today(), 365),
			"supports_direct_shipping": 1 if direct else 0,
			**kw,
		}
	).insert()


def make_sales_order(customer=None, variant=None, qty=2, eye="Right", submit=False):
	customer = customer or make_customer().name
	address = make_address(customer).name
	if not variant:
		product = make_lens_product()
		variant = make_variant(product.name)
	else:
		variant = frappe.get_doc("Product Variant", variant) if isinstance(variant, str) else variant
	so = frappe.get_doc(
		{
			"doctype": "Sales Order",
			"customer": customer,
			"shipping_address": address,
			"billing_address": address,
			"payment_method": "COD",
			"items": [
				{
					"product": variant.product,
					"product_variant": variant.name,
					"qty": qty,
					"eye": eye,
					"line_group": "g1",
				}
			],
		}
	).insert()
	if submit:
		so.submit()
	return so


def make_batch(variant, qty=10, expiry_days=400, warehouse="Main Warehouse", supplier=None, **kw):
	supplier = supplier or make_supplier().name
	return frappe.get_doc(
		{
			"doctype": "Stock Batch",
			"batch_no": uid("LOT"),
			"product_variant": variant,
			"supplier": supplier,
			"warehouse": warehouse,
			"manufacturing_date": add_days(today(), -30),
			"expiry_date": add_days(today(), expiry_days),
			"received_qty": qty,
			"available_qty": qty,
			**kw,
		}
	).insert()
