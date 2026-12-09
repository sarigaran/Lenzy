"""Public content: store/legal info (E-Commerce Rules display), FAQs, contact form."""

import frappe
from frappe import _
from frappe.rate_limiter import rate_limit
from frappe.utils import cint, flt, validate_email_address

from lens_commerce.api.utils import api_response
from lens_commerce.utils.india import normalize_mobile

ENQUIRY_CATEGORIES = ("General", "Order", "Product Complaint", "Adverse Event", "Grievance")


@frappe.whitelist(allow_guest=True, methods=["GET"])
def store_info():
	s = frappe.get_cached_doc("Lens Commerce Settings")
	return api_response(
		{
			"seller": {
				"legal_name": s.seller_legal_name,
				"address": s.seller_address,
				"gstin": s.seller_gstin,
				"state": s.seller_state,
				"medical_device_license_no": s.seller_medical_device_license_no,
			},
			"grievance_officer": {
				"name": s.grievance_officer_name,
				"email": s.grievance_officer_email,
				"phone": s.grievance_officer_phone,
			},
			"policies": {
				"privacy_policy_version": s.privacy_policy_version,
				"return_window_days": cint(s.return_window_days),
				"rx_required_mode": s.rx_required_mode,
			},
			"shipping": {
				"free_shipping_threshold": flt(s.free_shipping_threshold),
				"default_shipping_charge": flt(s.default_shipping_charge),
				"cod_enabled": bool(s.cod_enabled),
				"cod_charge": flt(s.cod_charge),
				"cod_max_order_value": flt(s.cod_max_order_value),
			},
		}
	)


@frappe.whitelist(allow_guest=True, methods=["GET"])
def list_faqs():
	rows = frappe.get_all(
		"FAQ",
		filters={"is_published": 1},
		fields=["name", "question", "answer", "category"],
		order_by="category asc, sort_order asc, creation asc",
	)
	return api_response(
		[{"id": r.name, "question": r.question, "answer": r.answer, "category": r.category} for r in rows]
	)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=3, seconds=60 * 60)
def submit_enquiry(
	full_name: str,
	email: str,
	subject: str,
	message: str,
	mobile: str | None = None,
	category: str = "General",
):
	full_name, subject, message = (full_name or "").strip(), (subject or "").strip(), (message or "").strip()
	if not full_name or not subject or not message:
		frappe.throw(_("Name, subject and message are required"))
	if len(message) > 5000 or len(subject) > 200 or len(full_name) > 140:
		frappe.throw(_("Your message is too long"))
	if not validate_email_address(email):
		frappe.throw(_("Enter a valid email address"))
	if mobile and not normalize_mobile(mobile):
		frappe.throw(_("Enter a valid 10-digit Indian mobile number"))
	if category not in ENQUIRY_CATEGORIES:
		category = "General"
	enquiry = frappe.get_doc(
		{
			"doctype": "Contact Enquiry",
			"full_name": full_name,
			"email": email,
			"mobile": mobile,
			"subject": subject,
			"message": message,
			"category": category,
			"ip_address": getattr(frappe.local, "request_ip", None),
		}
	).insert(ignore_permissions=True)
	return api_response({"id": enquiry.name})
