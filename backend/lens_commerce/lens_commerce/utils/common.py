"""Small helpers shared by DocType controllers."""

import re

import frappe
from frappe import _
from frappe.utils import cint, flt

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_SLUG_VALID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def slugify(text: str | None) -> str:
	return _SLUG_RE.sub("-", (text or "").lower()).strip("-")


def set_slug(doc, source_field: str):
	"""Fill `slug` from source_field when empty, normalise otherwise, and keep it unique."""
	doc.slug = slugify(doc.slug or doc.get(source_field))
	if not doc.slug or not _SLUG_VALID.match(doc.slug):
		frappe.throw(_("Slug must contain only lowercase letters, numbers and hyphens"))
	base, i = doc.slug, 2
	while frappe.db.exists(doc.doctype, {"slug": doc.slug, "name": ("!=", doc.name)}):
		doc.slug = f"{base}-{i}"
		i += 1


def ensure_unique_combination(doc, fields: list[str], label: str | None = None):
	"""Application-level composite unique check (DB index added via on_doctype_update)."""
	filters = {f: doc.get(f) for f in fields}
	filters["name"] = ("!=", doc.name)
	# NULL-safe: Frappe treats None filter as IS NULL via ("is", "not set")
	for f, v in list(filters.items()):
		if f != "name" and v in (None, ""):
			filters[f] = ("is", "not set")
	existing = frappe.db.exists(doc.doctype, filters)
	if existing:
		frappe.throw(
			_("{0} already exists: {1}").format(label or _(doc.doctype), existing),
			frappe.DuplicateEntryError,
		)


def block_changes_after_insert(doc):
	"""Ledger documents are insert-only."""
	if not doc.is_new() and not doc.flags.allow_ledger_update:
		frappe.throw(_("{0} is an immutable record and cannot be modified").format(_(doc.doctype)))


def block_delete(doc):
	if not doc.flags.allow_ledger_delete:
		frappe.throw(_("{0} is an immutable record and cannot be deleted").format(_(doc.doctype)))


def validate_positive_int(doc, field: str, allow_zero: bool = False):
	value = cint(doc.get(field))
	if value < 0 or (value == 0 and not allow_zero):
		frappe.throw(
			_("{0} must be greater than {1}").format(doc.meta.get_label(field), -1 if allow_zero else 0)
		)


def validate_price_not_above_mrp(doc, price_field="selling_price", mrp_field="mrp"):
	price, mrp = flt(doc.get(price_field)), flt(doc.get(mrp_field))
	if price and mrp and price > mrp:
		frappe.throw(_("Selling price cannot exceed MRP ({0})").format(mrp))


def format_power(value: float | None) -> str:
	"""-2.5 -> '-2.50', 1 -> '+1.00', 0 -> '0.00'."""
	v = flt(value, 2)
	if v == 0:
		return "0.00"
	return f"{v:+.2f}"
