import os

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import add_months, cint, flt, getdate, today

EYES = ("od", "os")
CLINICAL_FIELDS = (
	*(f"{eye}_{p}" for eye in EYES for p in ("sph", "cyl", "axis", "add", "bc", "dia", "brand")),
	"prescription_file",
	"prescription_date",
	"patient_name",
	"prescription_type",
)
ALLOWED_FILE_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
LOCKED_STATUSES = ("Approved", "Expired")


class Prescription(Document):
	def onload(self):
		"""Desk form open = access to health data; record it."""
		from lens_commerce.services import audit

		audit.log("View Sensitive", self.doctype, self.name)

	def validate(self):
		self.validate_dates()
		self.validate_eyes()
		self.validate_file()
		self.validate_locked()

	def validate_dates(self):
		rx_date = getdate(self.prescription_date)
		if rx_date > getdate(today()):
			frappe.throw(_("Prescription date cannot be in the future"))
		if not self.expiry_date:
			months = frappe.db.get_single_value("Lens Commerce Settings", "rx_validity_months") or 12
			self.expiry_date = add_months(rx_date, months)
		if getdate(self.expiry_date) <= rx_date:
			frappe.throw(_("Expiry date must be after the prescription date"))

	def validate_eyes(self):
		filled = [eye for eye in EYES if self.get(f"{eye}_sph") not in (None, "") or self.get(f"{eye}_cyl")]
		if not filled and not self.prescription_file and not self.flags.file_pending:
			frappe.throw(_("Enter values for at least one eye or attach the prescription"))
		for eye in EYES:
			label = _("Right eye") if eye == "od" else _("Left eye")
			sph, cyl, axis, add = (self.get(f"{eye}_{p}") for p in ("sph", "cyl", "axis", "add"))
			_check_power(label, "SPH", sph, -30, 20)
			_check_power(label, "CYL", cyl, -10, 10)
			_check_power(label, "ADD", add, 0, 4)
			if flt(cyl) and not cint(axis):
				frappe.throw(_("{0}: Axis is required when CYL is given").format(label))
			if cint(axis) and not flt(cyl):
				frappe.throw(_("{0}: Axis given without CYL").format(label))
			if cint(axis) and not 1 <= cint(axis) <= 180:
				frappe.throw(_("{0}: Axis must be between 1 and 180").format(label))
			bc, dia = self.get(f"{eye}_bc"), self.get(f"{eye}_dia")
			if flt(bc) and not 7 <= flt(bc) <= 10:
				frappe.throw(_("{0}: BC must be between 7.00 and 10.00").format(label))
			if flt(dia) and not 12 <= flt(dia) <= 16:
				frappe.throw(_("{0}: DIA must be between 12.00 and 16.00").format(label))

	def validate_file(self):
		if not self.prescription_file:
			return
		ext = os.path.splitext(self.prescription_file.split("?")[0])[1].lower()
		if ext not in ALLOWED_FILE_EXTENSIONS:
			frappe.throw(_("Prescription must be a PDF, JPG or PNG file"))
		if not self.prescription_file.startswith("/private/"):
			frappe.throw(_("Prescription files must be uploaded as private files"))

	def validate_locked(self):
		before = self.get_doc_before_save()
		if not before or before.status not in LOCKED_STATUSES:
			return
		changed = [f for f in CLINICAL_FIELDS if self.has_value_changed(f)]
		if changed:
			frappe.throw(_("An approved prescription cannot be edited. Upload a new prescription."))

	def is_valid_for_orders(self, on_date=None) -> bool:
		return (
			self.status == "Approved"
			and self.is_active
			and getdate(self.expiry_date) >= getdate(on_date or today())
		)


def _check_power(label, name, value, lo, hi):
	if value in (None, ""):
		return
	value = flt(value)
	if not lo <= value <= hi:
		frappe.throw(_("{0}: {1} must be between {2} and {3}").format(label, name, lo, hi))
	if round(value * 100) % 25:
		frappe.throw(_("{0}: {1} must be in 0.25 steps").format(label, name))


def on_doctype_update():
	frappe.db.add_index("Prescription", ["customer", "status"])
