import frappe

import lens_commerce
from lens_commerce.api.utils import api_response


@frappe.whitelist(allow_guest=True, methods=["GET"])
def health():
	"""Liveness check used by the Next.js BFF and deploy scripts."""
	frappe.db.sql("select 1")
	return api_response({"status": "ok", "app_version": lens_commerce.__version__})
