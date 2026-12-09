import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

NUMERIC_RANGES = {
	"BC": (7.0, 10.0),
	"DIA": (12.0, 16.0),
	"CYL": (-10.0, -0.25),
	"AXIS": (1, 180),
	"ADD": (0.25, 4.0),
}


class LensSpecification(Document):
	def validate(self):
		if frappe.db.get_value("Product", self.product, "product_type") != "Contact Lens":
			frappe.throw(_("Lens specifications apply only to contact lens products"))
		self.validate_sph_range()
		self.validate_options()

	def validate_sph_range(self):
		if self.sph_min is None or self.sph_max is None:
			return
		if flt(self.sph_min) > flt(self.sph_max):
			frappe.throw(_("SPH Min cannot exceed SPH Max"))
		if flt(self.sph_step) not in (0.25, 0.5):
			frappe.throw(_("SPH step must be 0.25 or 0.50"))
		for f in ("sph_min", "sph_max"):
			if round(flt(self.get(f)) * 100) % 25:
				frappe.throw(_("{0} must be in 0.25 steps").format(self.meta.get_label(f)))

	def validate_options(self):
		seen = set()
		for row in self.parameter_options:
			row.value = (row.value or "").strip()
			# ADD is numeric so variants can link it to a Lens Power
			if row.parameter in NUMERIC_RANGES:
				try:
					value = float(row.value)
				except ValueError:
					frappe.throw(_("Row {0}: {1} must be numeric").format(row.idx, row.parameter))
				lo, hi = NUMERIC_RANGES[row.parameter]
				if not lo <= value <= hi:
					frappe.throw(
						_("Row {0}: {1} must be between {2} and {3}").format(row.idx, row.parameter, lo, hi)
					)
				row.value = str(int(value)) if row.parameter == "AXIS" else f"{value:.2f}"
			key = (row.parameter, row.value.upper())
			if key in seen:
				frappe.throw(_("Row {0}: duplicate {1} {2}").format(row.idx, row.parameter, row.value))
			seen.add(key)

	def on_update(self):
		frappe.db.set_value("Product", self.product, "lens_specification", self.name)

	def on_trash(self):
		if frappe.db.get_value("Product", self.product, "is_published"):
			frappe.throw(_("Unpublish the product before deleting its specification"))
		frappe.db.set_value("Product", self.product, "lens_specification", None)

	# ---- helpers used by variant validation / generation
	def options_for(self, parameter: str) -> list[str]:
		return [row.value for row in self.parameter_options if row.parameter == parameter]

	def sph_values(self) -> list[float]:
		"""All SPH powers in range honouring the step change (e.g. 0.50 steps beyond ±6.00)."""
		if self.sph_min is None or self.sph_max is None:
			return []
		values, v = [], round(flt(self.sph_min) * 100)
		hi = round(flt(self.sph_max) * 100)
		change_at = round(flt(self.sph_step_change_at or 0) * 100)
		base_step = round(flt(self.sph_step or 0.25) * 100)
		while v <= hi:
			if v != 0 or self.include_plano:
				values.append(v / 100)
			# values beyond ±change_at use 0.50 steps
			step = 50 if change_at and abs(v + base_step) > change_at else base_step
			v += step
		return values
