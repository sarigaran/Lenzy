import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, now_datetime

from lens_commerce.utils.common import set_slug, validate_price_not_above_mrp

ALLOWED_GST_RATES = (0, 5, 12, 18, 28, 40)
_HSN_RE = re.compile(r"^\d{4}(\d{2}){0,2}$")


class Product(Document):
	def validate(self):
		set_slug(self, "product_name")
		self.validate_category()
		self.validate_type_fields()
		self.validate_pricing()
		self.validate_images()
		self.validate_publish()

	def validate_category(self):
		if frappe.db.get_value("Product Category", self.category, "is_group"):
			frappe.throw(_("Choose a leaf category, not the group {0}").format(self.category))

	def validate_type_fields(self):
		if self.product_type == "Contact Lens":
			if not self.lens_type:
				frappe.throw(_("Lens Type is required for contact lenses"))
			if not self.replacement_schedule:
				frappe.throw(_("Replacement Schedule is required for contact lenses"))
		else:
			self.lens_type = None
			self.replacement_schedule = None
			self.requires_prescription = 0
		if self.pack_size is not None and self.pack_size < 0:
			frappe.throw(_("Pack size cannot be negative"))

	def validate_pricing(self):
		if flt(self.selling_price) <= 0:
			frappe.throw(_("Selling price must be greater than 0"))
		validate_price_not_above_mrp(self)
		if flt(self.gst_rate) not in ALLOWED_GST_RATES:
			frappe.throw(_("GST rate must be one of {0}").format(", ".join(map(str, ALLOWED_GST_RATES))))
		self.hsn_code = (self.hsn_code or "").strip()
		if not _HSN_RE.match(self.hsn_code):
			frappe.throw(_("HSN code must be 4, 6 or 8 digits"))

	def validate_images(self):
		primaries = [d for d in self.images if d.is_primary]
		if len(primaries) > 1:
			frappe.throw(_("Only one image can be primary"))
		if self.images and not primaries:
			self.images[0].is_primary = 1
		for row in self.images:
			# storefront serves these directly; private files would 403
			if row.image and not row.image.startswith(("/files/", "http://", "https://")):
				frappe.throw(_("Row {0}: product images must be public files").format(row.idx))

	def validate_publish(self):
		if not self.is_published:
			self.published_on = None
			return
		missing = []
		if not self.images:
			missing.append(_("at least one image"))
		if self.is_new() or not frappe.db.exists("Product Variant", {"product": self.name, "is_active": 1}):
			missing.append(_("at least one active variant"))
		if self.product_type == "Contact Lens":
			if not self.lens_specification:
				missing.append(_("a lens specification"))
			if not self.device_license_no:
				missing.append(_("medical device licence number"))
			if not (self.manufacturer_name or self.importer_name):
				missing.append(_("manufacturer or importer details"))
		if missing:
			frappe.throw(_("Cannot publish. Missing: {0}").format(", ".join(missing)))
		self.published_on = self.published_on or now_datetime()

	def on_update(self):
		if self.product_type != "Contact Lens":
			from lens_commerce.services.variant_generator import ensure_default_variant

			ensure_default_variant(self.name)

	def on_trash(self):
		for dt in ("Sales Order Item", "Cart Item"):
			if frappe.db.exists(dt, {"product": self.name}):
				frappe.throw(_("Product is used in orders or carts. Unpublish it instead."))


def on_doctype_update():
	frappe.db.add_index("Product", ["is_published", "category"])
	frappe.db.add_index("Product", ["is_published", "brand"])
