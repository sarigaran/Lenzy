"""Customer-facing prescription management (upload, edit, submit, attach to an order).

Customers have no DocType permissions: every function takes the customer resolved from the
session and checks ownership itself. Clinical values are returned only to their owner.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, today

from lens_commerce.exceptions import InvalidTransitionError, LensCommerceError
from lens_commerce.services import rx_files, rx_policy, rx_verification

EYES = ("od", "os")
EYE_PARAMS = ("sph", "cyl", "axis", "add", "bc", "dia", "brand")
HEADER_FIELDS = (
	"patient_name",
	"relation",
	"prescription_type",
	"prescription_date",
	"expiry_date",
	"prescriber_name",
	"prescriber_registration_no",
	"clinic_name",
)
EDITABLE = (*HEADER_FIELDS, *(f"{e}_{p}" for e in EYES for p in EYE_PARAMS))
EDITABLE_STATUSES = ("Draft", "Rejected")
MAX_ACTIVE = 30
MAX_TEXT = 140


def _get_own(name: str, customer: str, for_update: bool = False):
	if not name or frappe.db.get_value("Prescription", name, "customer") != customer:
		frappe.throw(_("Prescription not found"), frappe.DoesNotExistError)
	doc = frappe.get_doc("Prescription", name, for_update=for_update)
	if not doc.is_active:
		frappe.throw(_("Prescription not found"), frappe.DoesNotExistError)
	return doc


def _clean(values: dict) -> dict:
	out = {}
	for field in EDITABLE:
		if field not in values:
			continue
		value = values[field]
		if isinstance(value, str):
			value = value.strip()[:MAX_TEXT]
		if value in ("", None):
			value = None
		elif field.endswith("_axis"):
			value = cint(value) or None
		elif field.split("_", 1)[-1] in ("sph", "cyl", "add", "bc", "dia"):
			value = flt(value)
		out[field] = value
	if out.get("relation") not in (None, "Self", "Spouse", "Child", "Parent", "Other"):
		frappe.throw(_("Invalid relation"))
	if out.get("prescription_type") not in (None, "Contact Lens", "Spectacle"):
		frappe.throw(_("Invalid prescription type"))
	return out


def _latest_note(name: str) -> str | None:
	rows = frappe.get_all(
		"Prescription Verification",
		filters={"prescription": name, "status": ("in", ("Needs Info", "Rejected"))},
		fields=["notes"],
		order_by="modified desc",
		limit=1,
	)
	return rows[0].notes if rows else None


def serialize(doc) -> dict:
	status = doc.status
	if status == "Approved" and doc.expiry_date and getdate(doc.expiry_date) < getdate(today()):
		status = "Expired"
	needs_info = status == "Draft" and bool(doc.rejection_reason)
	return {
		"id": doc.name,
		"patient_name": doc.patient_name,
		"relation": doc.relation,
		"prescription_type": doc.prescription_type,
		"prescription_date": doc.prescription_date,
		"expiry_date": doc.expiry_date,
		"prescriber_name": doc.prescriber_name,
		"prescriber_registration_no": doc.prescriber_registration_no,
		"clinic_name": doc.clinic_name,
		**{
			eye: {
				p: (cint(doc.get(f"{eye}_{p}")) or None)
				if p == "axis"
				else (doc.get(f"{eye}_{p}") or None)
				if p == "brand"
				else (flt(doc.get(f"{eye}_{p}"), 2) if doc.get(f"{eye}_{p}") else None)
				for p in EYE_PARAMS
			}
			for eye in EYES
		},
		"status": status,
		"needs_info": needs_info,
		"review_note": doc.rejection_reason if status in ("Rejected", "Draft") else None,
		"has_file": bool(doc.prescription_file),
		"file_type": rx_files.file_type(doc.prescription_file),
		"verified_on": doc.verified_on,
		"created": doc.creation,
		"can_edit": status in EDITABLE_STATUSES,
		"can_submit": status == "Draft",
		"can_delete": status in EDITABLE_STATUSES or not _in_use(doc.name),
		"usable": rx_policy.is_usable(doc.name, doc.customer),
	}


def _in_use(name: str) -> bool:
	return bool(
		frappe.db.exists("Sales Order", {"prescription": name, "docstatus": 1})
		or frappe.db.exists("Sales Order Item", {"prescription": name, "docstatus": 1})
	)


def list_for(customer: str) -> list[dict]:
	names = frappe.get_all(
		"Prescription",
		filters={"customer": customer, "is_active": 1},
		order_by="prescription_date desc, creation desc",
		pluck="name",
	)
	return [serialize(frappe.get_doc("Prescription", n)) for n in names]


def get(name: str, customer: str) -> dict:
	return serialize(_get_own(name, customer))


def _uploaded_file():
	request = getattr(frappe.local, "request", None)
	files = getattr(request, "files", None) if request else None
	upload = files.get("file") if files else None
	if not upload or not upload.filename:
		return None
	return upload.filename, upload.stream.read(rx_files.MAX_BYTES + 1)


def create(customer: str, values: dict, submit: bool = False, upload=None) -> dict:
	if frappe.db.count("Prescription", {"customer": customer, "is_active": 1}) >= MAX_ACTIVE:
		frappe.throw(_("You can keep up to {0} prescriptions. Delete old ones first.").format(MAX_ACTIVE))
	data = _clean(values)
	upload = upload if upload is not None else _uploaded_file()
	if upload:
		rx_files.validate(*upload)  # fail before anything is written
	doc = frappe.get_doc(
		{
			"doctype": "Prescription",
			"customer": customer,
			"status": "Draft",
			"is_active": 1,
			**{k: v for k, v in data.items() if v is not None},
		}
	)
	doc.relation = doc.relation or "Self"
	doc.prescription_type = doc.prescription_type or "Contact Lens"
	doc.flags.ignore_permissions = True
	# the file is attached right after insert (it needs the document name)
	doc.flags.file_pending = bool(upload)
	doc.insert()
	if upload:
		doc.db_set("prescription_file", rx_files.save(doc.name, *upload), update_modified=False)
	if submit:
		rx_verification.request(doc.name)
	return serialize(frappe.get_doc("Prescription", doc.name))


def update(customer: str, name: str, values: dict, upload=None) -> dict:
	doc = _get_own(name, customer, for_update=True)
	if doc.status not in EDITABLE_STATUSES:
		frappe.throw(_("Only draft or rejected prescriptions can be edited"), InvalidTransitionError)
	upload = upload if upload is not None else _uploaded_file()
	if upload:
		rx_files.validate(*upload)
	doc.update(_clean(values))
	if doc.status == "Rejected":
		doc.status = "Draft"
	old_file = doc.prescription_file
	if upload:
		doc.prescription_file = rx_files.save(doc.name, *upload)
	doc.flags.ignore_permissions = True
	doc.save()
	if upload and old_file:
		rx_files.remove(old_file, doc.name)
	return serialize(doc)


def submit(customer: str, name: str, order: str | None = None) -> dict:
	doc = _get_own(name, customer, for_update=True)
	if doc.status != "Draft":
		frappe.throw(_("This prescription is already {0}").format(_(doc.status)), InvalidTransitionError)
	if order:
		attach_to_order(customer, order, name)
	else:
		rx_verification.request(name)
	return serialize(frappe.get_doc("Prescription", name))


def delete(customer: str, name: str) -> None:
	doc = _get_own(name, customer, for_update=True)
	if _in_use(name) or doc.status not in EDITABLE_STATUSES:
		# keep records that orders or verifications rely on; hide them from the customer
		doc.db_set("is_active", 0)
		for v in frappe.get_all(
			"Prescription Verification",
			filters={
				"prescription": name,
				"sales_order": ("is", "not set"),
				"status": ("in", rx_verification.OPEN),
			},
			pluck="name",
		):
			frappe.delete_doc("Prescription Verification", v, ignore_permissions=True, force=True)
		return
	file_url = doc.prescription_file
	for v in frappe.get_all("Prescription Verification", filters={"prescription": name}, pluck="name"):
		frappe.delete_doc("Prescription Verification", v, ignore_permissions=True, force=True)
	frappe.delete_doc("Prescription", name, ignore_permissions=True, force=True)
	rx_files.remove(file_url, name)


def check_download(name: str) -> None:
	"""Owner (customer) or a role with Prescription read access. Support Agents are refused."""
	user = frappe.session.user
	customer = frappe.db.get_value("Customer Profile", {"user": user}, "name") if user != "Guest" else None
	owner = frappe.db.get_value("Prescription", name, "customer")
	if not owner:
		frappe.throw(_("Prescription not found"), frappe.DoesNotExistError)
	if customer and owner == customer:
		return
	if frappe.get_cached_value("User", user, "user_type") == "System User" and frappe.has_permission(
		"Prescription", "read", name
	):
		return
	from lens_commerce.services import audit

	def log_denial():
		audit.log("Permission Denied", "Prescription", name, remarks="download", user=user)

	log_denial()
	if not frappe.flags.in_test:
		# the failed request rolls back; record the denial again after that rollback
		frappe.db.after_rollback.add(lambda: (log_denial(), frappe.db.commit()))
	frappe.throw(_("Prescription not found"), frappe.DoesNotExistError)


# ---------------------------------------------------------------- orders


def attach_to_order(customer: str, order: str, name: str) -> str:
	"""Link a prescription to an order waiting for one and queue it for verification."""
	so = frappe.db.get_value(
		"Sales Order", order, ["customer", "status", "docstatus"], as_dict=True, for_update=True
	)
	if not so or so.customer != customer:
		frappe.throw(_("Order not found"), frappe.DoesNotExistError)
	if so.docstatus != 1 or so.status != "Prescription Pending":
		frappe.throw(_("This order is not waiting for a prescription"), InvalidTransitionError)
	doc = _get_own(name, customer)
	if doc.status in ("Rejected", "Expired"):
		frappe.throw(
			_("This prescription is {0}. Please upload a new one.").format(_(doc.status).lower()),
			LensCommerceError,
		)

	frappe.db.set_value("Sales Order", order, "prescription", name, update_modified=True)
	for row in frappe.get_all(
		"Sales Order Item",
		filters={"parent": order, "parenttype": "Sales Order"},
		fields=["name", "product", "eye"],
	):
		if row.eye != "N/A" and rx_policy.product_requires_rx(row.product):
			frappe.db.set_value("Sales Order Item", row.name, "prescription", name)

	rx_verification.request(name, order)
	return rx_verification.sync_order(order, source="Customer", reason="Prescription attached")
