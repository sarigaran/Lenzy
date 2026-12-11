"""Private prescription files: upload validation (size, extension, magic bytes) and audited download.

Files are stored as private Frappe File docs with random names, attached to the Prescription.
They are never exposed by URL to customers: downloads go through `prescriptions.download`,
which checks ownership/role and writes an Audit Log "Download File" row.
"""

import mimetypes
import secrets

import frappe
from frappe import _

from lens_commerce.exceptions import LensCommerceError
from lens_commerce.services import audit

MAX_BYTES = 5 * 1024 * 1024

# extension -> (mime type, magic byte prefixes)
ALLOWED = {
	"pdf": ("application/pdf", (b"%PDF-",)),
	"jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
	"png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
}
EXT_ALIASES = {"jpeg": "jpg"}


class InvalidFileError(LensCommerceError):
	pass


def sniff(content: bytes) -> str | None:
	"""Return the canonical extension for `content`, or None when it is not an allowed type."""
	for ext, (_mime, magics) in ALLOWED.items():
		if any(content.startswith(m) for m in magics):
			return ext
	return None


def validate(filename: str, content: bytes) -> str:
	"""Validate an upload and return its canonical extension."""
	if not content:
		frappe.throw(_("The file is empty"), InvalidFileError)
	if len(content) > MAX_BYTES:
		frappe.throw(_("The file is larger than 5 MB"), InvalidFileError)
	ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
	ext = EXT_ALIASES.get(ext, ext)
	if ext not in ALLOWED:
		frappe.throw(_("Upload a PDF, JPG or PNG file"), InvalidFileError)
	actual = sniff(content)
	if actual != ext:
		# extension and content disagree (renamed executable, HTML, etc.)
		frappe.throw(_("The file does not look like a valid {0}").format(ext.upper()), InvalidFileError)
	if ext == "pdf":
		_check_pdf(content)
	return ext


def _check_pdf(content: bytes) -> None:
	"""Reject unreadable PDFs and PDFs carrying JavaScript."""
	from frappe.utils.pdf import pdf_contains_js

	try:
		has_js = pdf_contains_js(content)
	except Exception:
		frappe.throw(
			_("The PDF could not be read. Please upload a clear photo or another PDF."), InvalidFileError
		)
	if has_js:
		frappe.throw(_("PDFs with embedded scripts are not accepted"), InvalidFileError)


def save(prescription: str, filename: str, content: bytes) -> str:
	"""Store `content` as a private file attached to `prescription`; returns the file URL."""
	ext = validate(filename, content)
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": f"rx-{secrets.token_hex(12)}.{ext}",
			"content": content,
			"is_private": 1,
			"attached_to_doctype": "Prescription",
			"attached_to_name": prescription,
			"attached_to_field": "prescription_file",
		}
	)
	file.flags.ignore_permissions = True
	file.insert()
	return file.file_url


def remove(file_url: str | None, prescription: str) -> None:
	if not file_url:
		return
	for name in frappe.get_all(
		"File",
		filters={
			"file_url": file_url,
			"attached_to_doctype": "Prescription",
			"attached_to_name": prescription,
		},
		pluck="name",
	):
		frappe.delete_doc("File", name, ignore_permissions=True, force=True)


def file_type(file_url: str | None) -> str | None:
	if not file_url:
		return None
	ext = file_url.rsplit(".", 1)[-1].lower()
	return EXT_ALIASES.get(ext, ext)


def stream(prescription: str) -> None:
	"""Put the prescription file into the response (caller has checked access)."""
	file_url = frappe.db.get_value("Prescription", prescription, "prescription_file")
	if not file_url:
		frappe.throw(_("This prescription has no file"), frappe.DoesNotExistError)
	name = frappe.db.get_value(
		"File",
		{"file_url": file_url, "attached_to_doctype": "Prescription", "attached_to_name": prescription},
		"name",
	)
	if not name:
		frappe.throw(_("File not found"), frappe.DoesNotExistError)
	content = frappe.get_doc("File", name).get_content()
	ext = file_type(file_url)
	audit.log("Download File", "Prescription", prescription, remarks=file_url.rsplit("/", 1)[-1])
	frappe.local.response.filename = f"{prescription}.{ext}"
	frappe.local.response.filecontent = content
	frappe.local.response.type = "download"
	frappe.local.response.display_content_as = "inline"  # open in the browser's image/PDF viewer
	frappe.local.response.content_type = ALLOWED.get(ext, (mimetypes.guess_type(file_url)[0],))[0]
