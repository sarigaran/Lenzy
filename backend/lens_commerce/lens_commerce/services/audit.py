"""Audit logging (DPDP / CERT-In). Writes insert-only Audit Log rows.

Sensitive values are never stored: masked fields are recorded as changed, without values.
Failed logins are already recorded by Frappe (Activity Log, "Authentication Log").
"""

import json

import frappe
from frappe.model import no_value_fields, table_fields

# DocTypes whose lifecycle events are audited (wired in hooks.doc_events)
AUDITED_DOCTYPES = (
	"Lens Commerce Settings",
	"Customer Profile",
	"Customer Address",
	"Product",
	"Product Variant",
	"Supplier",
	"Supplier Product",
	"Stock Batch",
	"Prescription",
	"Prescription Verification",
	"Sales Order",
	"Purchase Order",
	"Fulfilment",
	"Shipment",
	"Payment Record",
	"Return Request",
	"Refund Record",
	"Coupon",
)

ALWAYS_MASKED = {
	"Customer Profile": {"date_of_birth", "email_verification_hash"},
	"Customer Address": {"phone", "address_line1", "address_line2", "landmark", "gstin"},
	"Prescription": {"patient_name"},
	"Lens Commerce Settings": {"revalidate_secret"},
}

MAX_CHANGES = 50
MASK = "***"

EVENT_ACTIONS = {
	"on_submit": "Submit",
	"on_cancel": "Cancel",
	"on_trash": "Delete",
	"on_update_after_submit": "Update",
}


def log(
	action: str,
	reference_doctype: str | None = None,
	reference_name: str | None = None,
	changes: list | dict | None = None,
	remarks: str | None = None,
	user: str | None = None,
):
	request = getattr(frappe.local, "request", None)
	frappe.get_doc(
		{
			"doctype": "Audit Log",
			"timestamp": frappe.utils.now_datetime(),
			"user": user or frappe.session.user,
			"action": action,
			"reference_doctype": reference_doctype,
			"reference_name": reference_name,
			"changes": json.dumps(changes, default=str) if changes else None,
			"remarks": remarks,
			"ip_address": getattr(frappe.local, "request_ip", None),
			"user_agent": (request.headers.get("User-Agent") or "")[:500] if request else None,
		}
	).insert(ignore_permissions=True)


def _skip() -> bool:
	f = frappe.flags
	return bool(f.in_install or f.in_migrate or f.in_patch or f.in_import or f.in_setup_wizard)


def on_doc_event(doc, method=None):
	if _skip():
		return
	if method == "on_update":
		if getattr(doc, "_action", None) in ("submit", "cancel"):
			return  # Frappe also fires on_update on submit/cancel; on_submit/on_cancel log those
		before = doc.get_doc_before_save()
		if before is None:
			log("Create", doc.doctype, doc.name)
			return
		changes = diff(before, doc)
		if changes:
			action = "Status Change" if any(c["field"] == "status" for c in changes) else "Update"
			log(action, doc.doctype, doc.name, changes)
		return
	if method == "on_update_after_submit":
		before = doc.get_doc_before_save()
		changes = diff(before, doc) if before else None
		if changes:
			log("Update", doc.doctype, doc.name, changes)
		return
	if method in EVENT_ACTIONS:
		log(EVENT_ACTIONS[method], doc.doctype, doc.name)


def diff(before, after) -> list[dict]:
	masked = masked_fields(after)
	changes = []
	for df in after.meta.fields:
		if df.fieldtype in no_value_fields and df.fieldtype not in table_fields:
			continue
		name = df.fieldname
		if df.fieldtype in table_fields:
			old_n, new_n = len(before.get(name) or []), len(after.get(name) or [])
			old_rows = [r.as_dict(no_default_fields=True) for r in before.get(name) or []]
			new_rows = [r.as_dict(no_default_fields=True) for r in after.get(name) or []]
			if old_rows != new_rows:
				changes.append({"field": name, "rows_before": old_n, "rows_after": new_n})
			continue
		old, new = before.get(name), after.get(name)
		if _normalise(old) == _normalise(new):
			continue
		if name in masked:
			changes.append({"field": name, "masked": True})
		else:
			changes.append({"field": name, "from": old, "to": new})
		if len(changes) >= MAX_CHANGES:
			changes.append({"truncated": True})
			break
	return changes


def masked_fields(doc) -> set[str]:
	fields = set(ALWAYS_MASKED.get(doc.doctype, ()))
	for df in doc.meta.fields:
		# permlevel > 0 fields hold restricted data (clinical values, internal notes, gateway payloads)
		if df.permlevel or df.fieldtype == "Password":
			fields.add(df.fieldname)
	return fields


def _normalise(value):
	if value in (None, ""):
		return None
	return str(value)


# ---- session hooks
def on_login(login_manager):
	log("Login", "User", login_manager.user, user=login_manager.user)


def on_logout(login_manager):
	user = getattr(login_manager, "user", None) or frappe.session.user
	log("Logout", "User", user, user=user)
