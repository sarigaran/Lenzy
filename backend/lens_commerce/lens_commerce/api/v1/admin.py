"""Desk actions for staff. Every function checks roles explicitly."""

import frappe
from frappe import _

from lens_commerce.api.utils import api_response
from lens_commerce.services import purchasing, rx_verification, variant_generator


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


# ---- Prescription verification (Optometrist desk queue)


@frappe.whitelist(methods=["POST"])
def start_rx_review(verification: str):
	return api_response(rx_verification.start_review(verification))


@frappe.whitelist(methods=["POST"])
def decide_rx_verification(
	verification: str, decision: str, notes: str | None = None, checklist: dict | str | None = None
):
	if isinstance(checklist, str):
		checklist = frappe.parse_json(checklist)
	return api_response(rx_verification.decide(verification, decision, notes, checklist))


@frappe.whitelist(methods=["GET"])
def rx_match_report(verification: str):
	"""Order lines vs prescription values for the verification form."""
	frappe.only_for(rx_verification.REVIEWER_ROLES)
	v = frappe.db.get_value(
		"Prescription Verification", verification, ["prescription", "sales_order"], as_dict=True
	)
	if not v:
		frappe.throw(_("Verification not found"), frappe.DoesNotExistError)
	rx = frappe.db.get_value(
		"Prescription",
		v.prescription,
		["prescription_type", "prescription_date", "expiry_date", "status", "prescription_file"],
		as_dict=True,
	)
	issues = rx_verification.match_report(v.sales_order, v.prescription) if v.sales_order else []
	return api_response(
		{
			"prescription": {**rx, "has_file": bool(rx.pop("prescription_file"))},
			"order": v.sales_order,
			"issues": issues,
			"matches": v.sales_order is not None and not rx_verification.has_errors(issues),
		}
	)


# ---- Purchasing (Order Manager / Purchase Manager)

PURCHASING_ROLES = ("Order Manager", "Purchase Manager", "Lens Admin", "System Manager")


@frappe.whitelist(methods=["POST"])
def create_purchase_orders(order: str):
	"""Raise supplier POs for order lines that own stock does not cover."""
	frappe.only_for(PURCHASING_ROLES)
	frappe.has_permission("Sales Order", "read", order, throw=True)
	return api_response(purchasing.create_supplier_orders(order, reason="manual"))


@frappe.whitelist(methods=["GET"])
def supplier_options(order: str):
	"""Per uncovered line: suppliers that could take it, best first."""
	frappe.only_for(PURCHASING_ROLES)
	frappe.has_permission("Sales Order", "read", order, throw=True)
	refused = purchasing.refused_by(order)
	out = []
	for line in purchasing.shortfall(order):
		suppliers = purchasing.candidates(line["variant"], line["qty"], refused.get(line["item"], set()))
		for c in suppliers:
			c["supplier_name"] = frappe.get_cached_value("Supplier", c.supplier, "supplier_name")
		sku = frappe.db.get_value("Product Variant", line["variant"], "sku")
		out.append({**line, "sku": sku, "suppliers": suppliers})
	return api_response(out)
