"""Public catalogue API (guest access)."""

import frappe
from frappe.rate_limiter import rate_limit

from lens_commerce.api.utils import api_response, page_meta, paginate
from lens_commerce.services import catalog


@frappe.whitelist(allow_guest=True, methods=["GET"])
def list_products(page: int | None = None, page_size: int | None = None, **filters):
	page, page_size, _offset = paginate(page, page_size)
	query = catalog.parse_query(**filters)
	items, total = catalog.list_products(query, page, page_size)
	return api_response(items, page_meta(page, page_size, total))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_facets(**filters):
	return api_response(catalog.get_facets(catalog.parse_query(**filters)))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_product(slug: str):
	return api_response(catalog.get_product_detail(slug))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_variant_options(slug: str):
	return api_response(catalog.get_variant_options(catalog.get_published_product_name(slug)))


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=120, seconds=60)
def resolve_variant(
	slug: str,
	sph: float | None = None,
	cyl: float | None = None,
	axis: int | None = None,
	add: float | None = None,
	bc: float | None = None,
	dia: float | None = None,
	color: str | None = None,
):
	return api_response(
		catalog.resolve_variant(slug, sph=sph, cyl=cyl, axis=axis, add=add, bc=bc, dia=dia, color=color)
	)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def list_brands():
	return api_response(catalog.list_brands())


@frappe.whitelist(allow_guest=True, methods=["GET"])
def get_brand(slug: str):
	return api_response(catalog.get_brand(slug))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def list_categories():
	return api_response(catalog.category_tree())


@frappe.whitelist(allow_guest=True, methods=["GET"])
@rate_limit(limit=30, seconds=60)
def search_suggest(q: str):
	return api_response(catalog.search_suggest(q))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def home():
	return api_response(catalog.home())
