import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from lens_commerce.product_catalog.doctype.lens_power.lens_power import get_power_value
from lens_commerce.utils.common import ensure_unique_combination, format_power, validate_price_not_above_mrp

COMBO_FIELDS = ["product", "sph", "cyl", "axis", "add_power", "base_curve", "diameter", "color"]


class ProductVariant(Document):
	def validate(self):
		product = frappe.get_cached_doc("Product", self.product)
		self.validate_power_types()
		if product.product_type == "Contact Lens":
			self.validate_lens_type_rules(product.lens_type)
			self.validate_against_spec(product.lens_specification)
		else:
			for f in ("sph", "cyl", "axis", "add_power", "base_curve", "diameter"):
				self.set(f, None)
		validate_price_not_above_mrp(self)
		if self.selling_price and not self.mrp and flt(self.selling_price) > flt(product.mrp):
			frappe.throw(_("Selling price cannot exceed product MRP ({0})").format(product.mrp))
		self.color = (self.color or "").strip() or None
		ensure_unique_combination(self, COMBO_FIELDS, "Variant with the same parameters")
		self.sku = (self.sku or "").strip().upper() or self.build_sku()

	def validate_power_types(self):
		for field, expected in (("sph", "SPH"), ("cyl", "CYL"), ("add_power", "ADD")):
			if (
				self.get(field)
				and frappe.get_cached_value("Lens Power", self.get(field), "power_type") != expected
			):
				frappe.throw(_("{0} must be a {1} power").format(self.meta.get_label(field), expected))

	def validate_lens_type_rules(self, lens_type: str):
		if lens_type != "Plano Cosmetic" and not self.sph:
			frappe.throw(_("SPH is required"))
		has_cyl = bool(self.cyl)
		if has_cyl != bool(self.axis):
			frappe.throw(_("CYL and Axis must be given together"))
		if self.axis and not 1 <= cint(self.axis) <= 180:
			frappe.throw(_("Axis must be between 1 and 180"))
		if lens_type == "Toric" and not has_cyl:
			frappe.throw(_("Toric lenses need CYL and Axis"))
		if lens_type != "Toric" and has_cyl:
			frappe.throw(_("Only toric lenses can have CYL"))
		if lens_type == "Multifocal" and not self.add_power:
			frappe.throw(_("Multifocal lenses need ADD"))
		if lens_type != "Multifocal" and self.add_power:
			frappe.throw(_("Only multifocal lenses can have ADD"))
		if lens_type in ("Coloured", "Plano Cosmetic") and not self.color:
			frappe.throw(_("Colour is required for coloured lenses"))

	def validate_against_spec(self, spec_name: str | None):
		if not spec_name:
			frappe.throw(_("Create the product's lens specification before adding variants"))
		spec = frappe.get_cached_doc("Lens Specification", spec_name)

		def check(parameter: str, value, label: str):
			options = spec.options_for(parameter)
			if value in (None, "") or not options:
				return
			if parameter == "COLOR":
				ok = str(value).strip().upper() in {o.upper() for o in options}
			else:
				ok = any(abs(flt(o) - flt(value)) < 0.001 for o in options if _is_number(o))
			if not ok:
				frappe.throw(_("{0} {1} is not offered for this product").format(label, value))

		sph = get_power_value(self.sph)
		if sph is not None and spec.sph_min is not None and spec.sph_max is not None:
			if not any(abs(sph - v) < 0.001 for v in spec.sph_values()):
				frappe.throw(_("SPH {0} is outside the product's power range").format(format_power(sph)))
		check("CYL", get_power_value(self.cyl), "CYL")
		check("AXIS", self.axis, "Axis")
		check("ADD", get_power_value(self.add_power), "ADD")
		check("BC", self.base_curve, "Base curve")
		check("DIA", self.diameter, "Diameter")
		check("COLOR", self.color, "Colour")
		if spec.options_for("BC") and not self.base_curve:
			frappe.throw(_("Base curve is required"))
		if spec.options_for("DIA") and not self.diameter:
			frappe.throw(_("Diameter is required"))

	def build_sku(self) -> str:
		parts = [self.product]
		if self.sph:
			parts.append("S" + format_power(get_power_value(self.sph)))
		if self.cyl:
			parts.append("C" + format_power(get_power_value(self.cyl)))
		if self.axis:
			parts.append(f"A{cint(self.axis):03d}")
		if self.add_power:
			parts.append("ADD" + format_power(get_power_value(self.add_power)))
		if self.base_curve:
			parts.append(f"BC{flt(self.base_curve):.2f}")
		if self.diameter:
			parts.append(f"D{flt(self.diameter):.2f}")
		if self.color:
			parts.append(self.color.upper().replace(" ", ""))
		return "-".join(parts)

	def on_trash(self):
		for dt in ("Sales Order Item", "Stock Batch", "Cart Item"):
			if frappe.db.exists(dt, {"product_variant": self.name}):
				frappe.throw(_("Variant is in use. Deactivate it instead."))


def _is_number(value) -> bool:
	try:
		float(value)
		return True
	except (TypeError, ValueError):
		return False


def on_doctype_update():
	frappe.db.add_index("Product Variant", ["product", "is_active"])
