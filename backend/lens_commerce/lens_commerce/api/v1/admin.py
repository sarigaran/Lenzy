"""Desk actions for staff. Every function checks roles explicitly."""

import frappe
from frappe import _

from lens_commerce.api.utils import api_response
from lens_commerce.services import variant_generator


@frappe.whitelist(methods=["POST"])
def generate_variants(spec: str):
	frappe.only_for(("Catalog Manager", "Lens Admin", "System Manager"))
	frappe.has_permission("Lens Specification", "write", spec, throw=True)
	spec_doc = frappe.get_doc("Lens Specification", spec)
	combos = variant_generator.build_combinations(spec_doc)
	if len(combos) > variant_generator.BACKGROUND_THRESHOLD:
		frappe.enqueue(
			variant_generator.generate_variants_job,
			queue="long",
			timeout=1800,
			spec_name=spec,
			user=frappe.session.user,
			enqueue_after_commit=True,
		)
		return api_response(
			{"queued": True, "total": len(combos)},
		)
	return api_response(variant_generator.generate_variants(spec))


@frappe.whitelist(methods=["GET"])
def preview_variants(spec: str):
	frappe.only_for(("Catalog Manager", "Lens Admin", "System Manager"))
	spec_doc = frappe.get_doc("Lens Specification", spec)
	combos = variant_generator.build_combinations(spec_doc)
	existing = variant_generator.existing_keys(spec_doc.product)
	return api_response({"total": len(combos), "existing": len(existing), "message": _("Ready to generate")})
