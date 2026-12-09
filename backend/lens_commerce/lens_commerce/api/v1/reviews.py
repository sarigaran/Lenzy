"""Product reviews. Only verified purchases may review; reviews are moderated before display."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, escape_html

from lens_commerce.api.utils import api_response, page_meta, paginate, require_customer
from lens_commerce.services.catalog import get_published_product_name

MAX_TITLE = 140
MAX_BODY = 3000
REVIEWABLE_STATUSES = ("Delivered", "Return Requested", "Returned", "Refunded")


@frappe.whitelist(allow_guest=True, methods=["GET"])
def list_reviews(slug: str, page: int | None = None, page_size: int | None = None):
	product = get_published_product_name(slug)
	page, page_size, offset = paginate(page, page_size)
	filters = {"product": product, "status": "Approved"}
	total = frappe.db.count("Review", filters)
	rows = frappe.get_all(
		"Review",
		filters=filters,
		fields=["name", "rating", "title", "body", "customer", "sales_order", "creation"],
		order_by="creation desc",
		limit_start=offset,
		limit_page_length=page_size,
	)
	names = {
		r.customer: frappe.db.get_value("Customer Profile", r.customer, "full_name")
		for r in rows
		if r.customer
	}
	distribution = dict(
		frappe.db.sql(
			"select rating, count(*) from `tabReview` where product=%s and status='Approved' group by rating",
			product,
		)
	)
	items = [
		{
			"id": r.name,
			"rating": r.rating,
			"title": r.title,
			"body": r.body,
			"author": _display_name(names.get(r.customer)),
			"verified_purchase": bool(r.sales_order),
			"date": str(r.creation.date()),
		}
		for r in rows
	]
	meta = page_meta(page, page_size, total)
	meta["distribution"] = {str(i): cint(distribution.get(i)) for i in range(1, 6)}
	return api_response(items, meta)


def _display_name(full_name: str | None) -> str:
	"""First name + last initial, to avoid exposing full names publicly."""
	if not full_name:
		return _("Customer")
	parts = full_name.split()
	return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


def find_reviewable_order(customer: str, product: str) -> str | None:
	rows = frappe.db.sql(
		"""
		select so.name from `tabSales Order` so
		join `tabSales Order Item` soi on soi.parent = so.name and soi.parenttype = 'Sales Order'
		where so.customer = %(customer)s and so.docstatus = 1 and so.status in %(statuses)s
			and soi.product = %(product)s
		order by so.order_date desc limit 1
		""",
		{"customer": customer, "product": product, "statuses": REVIEWABLE_STATUSES},
	)
	return rows[0][0] if rows else None


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=5, seconds=24 * 60 * 60)
def create_review(slug: str, rating: int, title: str | None = None, body: str | None = None):
	customer = require_customer()
	product = get_published_product_name(slug)
	if frappe.db.exists("Review", {"customer": customer, "product": product}):
		frappe.throw(_("You have already reviewed this product"), frappe.DuplicateEntryError)
	order = find_reviewable_order(customer, product)
	if not order:
		frappe.throw(_("You can review products from your delivered orders"), frappe.PermissionError)
	review = frappe.get_doc(
		{
			"doctype": "Review",
			"product": product,
			"customer": customer,
			"sales_order": order,
			"rating": cint(rating),
			"title": escape_html((title or "").strip()[:MAX_TITLE]),
			"body": escape_html((body or "").strip()[:MAX_BODY]),
			"status": "Pending",
		}
	).insert(ignore_permissions=True)
	return api_response({"id": review.name, "status": review.status})


@frappe.whitelist(methods=["GET"])
def my_reviews():
	customer = require_customer()
	rows = frappe.db.sql(
		"""
		select r.name, r.rating, r.title, r.body, r.status, r.creation, p.slug, p.product_name
		from `tabReview` r join `tabProduct` p on p.name = r.product
		where r.customer = %s order by r.creation desc
		""",
		customer,
		as_dict=True,
	)
	return api_response(
		[
			{
				"id": r.name,
				"rating": r.rating,
				"title": r.title,
				"body": r.body,
				"status": r.status,
				"date": str(r.creation.date()),
				"product": {"slug": r.slug, "name": r.product_name},
			}
			for r in rows
		]
	)
