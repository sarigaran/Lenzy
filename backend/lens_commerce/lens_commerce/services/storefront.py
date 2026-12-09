"""Tell the Next.js storefront to drop cached pages when catalogue data changes."""

import frappe
import requests

TIMEOUT_SECONDS = 5


def tags_for(doc) -> list[str]:
	if doc.doctype == "Product":
		return ["products", f"product:{doc.slug}"]
	if doc.doctype == "Product Variant":
		slug = frappe.db.get_value("Product", doc.product, "slug")
		return ["products", f"product:{slug}"]
	if doc.doctype == "Brand":
		return ["brands", f"brand:{doc.slug}", "products"]
	if doc.doctype == "Product Category":
		return ["categories", "products"]
	if doc.doctype == "Review":
		slug = frappe.db.get_value("Product", doc.product, "slug")
		return [f"product:{slug}"]
	return []


def on_catalog_change(doc, method=None):
	if frappe.flags.in_install or frappe.flags.in_migrate:
		return
	if frappe.flags.in_test and not frappe.flags.lens_test_revalidate:
		return
	settings = frappe.get_cached_doc("Lens Commerce Settings")
	if not settings.storefront_revalidate_url:
		return
	tags = tags_for(doc)
	if tags:
		frappe.enqueue(
			post_revalidate,
			queue="short",
			tags=tags,
			enqueue_after_commit=True,
			deduplicate=False,
		)


def post_revalidate(tags: list[str]):
	settings = frappe.get_cached_doc("Lens Commerce Settings")
	url = settings.storefront_revalidate_url
	if not url:
		return
	secret = settings.get_password("revalidate_secret", raise_exception=False)
	try:
		response = requests.post(
			url, json={"tags": tags}, headers={"x-revalidate-secret": secret or ""}, timeout=TIMEOUT_SECONDS
		)
		response.raise_for_status()
	except requests.RequestException:
		frappe.log_error(title="Storefront revalidation failed", message=f"tags={tags}")
