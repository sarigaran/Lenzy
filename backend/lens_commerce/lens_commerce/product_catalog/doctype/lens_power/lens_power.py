import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from lens_commerce.utils.common import format_power

# (min, max) allowed per power type
RANGES = {"SPH": (-30.0, 20.0), "CYL": (-10.0, -0.25), "ADD": (0.25, 4.0)}


def lens_power_name(power_type: str, value: float) -> str:
	return f"{power_type} {format_power(value)}"


class LensPower(Document):
	def autoname(self):
		self.name = lens_power_name(self.power_type, self.value)

	def validate(self):
		self.value = flt(self.value, 2)
		lo, hi = RANGES[self.power_type]
		if not lo <= self.value <= hi:
			frappe.throw(_("{0} must be between {1} and {2}").format(self.power_type, lo, hi))
		if round(self.value * 100) % 25:
			frappe.throw(_("Power must be in 0.25 steps"))
		self.display_value = format_power(self.value)
		self.sort_order = round(self.value * 100)
		if not self.is_new() and self.name != lens_power_name(self.power_type, self.value):
			frappe.throw(_("Power type and value cannot be changed; create a new Lens Power"))


def get_power_value(name: str | None) -> float | None:
	if not name:
		return None
	return flt(frappe.get_cached_value("Lens Power", name, "value"), 2)
