import frappe

from lens_commerce.api.utils import api_response, require_customer
from lens_commerce.services import catalog

MAX_WISHLIST_ITEMS = 100


@frappe.whitelist(methods=["GET"])
def get():
	customer = require_customer()
	rows = frappe.db.sql(
		f"""
		select p.name, p.slug, p.product_name, p.brand, b.slug as brand_slug, p.category, p.product_type,
			p.lens_type, p.replacement_schedule, p.pack_size, p.mrp, p.selling_price, p.avg_rating,
			p.review_count, p.requires_prescription,
			{catalog.PRIMARY_IMAGE_SQL} as image, {catalog.PRODUCT_IN_STOCK_SQL} as in_stock
		from `tabWishlist Item` w
		join `tabProduct` p on p.name = w.product
		join `tabBrand` b on b.name = p.brand
		where w.customer = %s and p.is_published = 1
		order by w.added_on desc
		""",
		customer,
		as_dict=True,
	)
	return api_response([catalog.product_card(r) for r in rows])


@frappe.whitelist(methods=["POST"])
def add(slug: str):
	customer = require_customer()
	product = catalog.get_published_product_name(slug)
	if not frappe.db.exists("Wishlist Item", {"customer": customer, "product": product}):
		if frappe.db.count("Wishlist Item", {"customer": customer}) >= MAX_WISHLIST_ITEMS:
			frappe.throw(frappe._("Your wishlist is full"))
		frappe.get_doc({"doctype": "Wishlist Item", "customer": customer, "product": product}).insert(
			ignore_permissions=True
		)
	return api_response({"slug": slug, "in_wishlist": True})


@frappe.whitelist(methods=["POST"])
def remove(slug: str):
	customer = require_customer()
	product = frappe.db.get_value("Product", {"slug": slug}, "name")
	if product:
		frappe.db.delete("Wishlist Item", {"customer": customer, "product": product})
	return api_response({"slug": slug, "in_wishlist": False})
