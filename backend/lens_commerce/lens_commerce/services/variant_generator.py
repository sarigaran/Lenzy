"""Create Product Variants (SKUs) from a Lens Specification.

Each combination of SPH x CYL x AXIS x ADD x BC x DIA x COLOR that the lens type allows
becomes one variant. Existing combinations are skipped, so re-running is safe.
"""

import itertools

import frappe
from frappe import _
from frappe.utils import cint, flt

from lens_commerce.product_catalog.doctype.lens_power.lens_power import lens_power_name

MAX_VARIANTS_PER_RUN = 6000
BACKGROUND_THRESHOLD = 300

# which parameters each lens type uses
LENS_TYPE_PARAMS = {
	"Spherical": {"SPH", "BC", "DIA"},
	"Toric": {"SPH", "CYL", "AXIS", "BC", "DIA"},
	"Multifocal": {"SPH", "ADD", "BC", "DIA"},
	"Coloured": {"SPH", "BC", "DIA", "COLOR"},
	"Plano Cosmetic": {"BC", "DIA", "COLOR"},
}


def build_combinations(spec) -> list[dict]:
	lens_type = frappe.db.get_value("Product", spec.product, "lens_type")
	params = LENS_TYPE_PARAMS.get(lens_type)
	if not params:
		frappe.throw(_("Set the product's lens type before generating variants"))

	def values(param):
		if param not in params:
			return [None]
		if param == "SPH":
			vals = spec.sph_values()
			if not vals:
				frappe.throw(_("Set the SPH range on the specification"))
			return vals
		vals = spec.options_for(param)
		if not vals:
			frappe.throw(_("Add at least one {0} option for a {1} lens").format(param, lens_type))
		if param == "COLOR":
			return vals
		if param == "AXIS":
			return [cint(v) for v in vals]
		return [flt(v, 2) for v in vals]

	axes = ("SPH", "CYL", "AXIS", "ADD", "BC", "DIA", "COLOR")
	combos = [dict(zip(axes, combo, strict=True)) for combo in itertools.product(*(values(a) for a in axes))]
	if len(combos) > MAX_VARIANTS_PER_RUN:
		frappe.throw(
			_("{0} combinations exceed the limit of {1}. Narrow the SPH range or options.").format(
				len(combos), MAX_VARIANTS_PER_RUN
			)
		)
	return combos


def _combo_key(sph, cyl, axis, add, bc, dia, color):
	def num(v):
		return None if v in (None, "") else round(flt(v), 2)

	return (
		num(sph),
		num(cyl),
		cint(axis) or None,
		num(add),
		num(bc),
		num(dia),
		(color or "").upper() or None,
	)


def existing_keys(product: str) -> set:
	rows = frappe.db.sql(
		"""
		select sph.value, cyl.value, v.axis, ad.value, v.base_curve, v.diameter, v.color
		from `tabProduct Variant` v
		left join `tabLens Power` sph on sph.name = v.sph
		left join `tabLens Power` cyl on cyl.name = v.cyl
		left join `tabLens Power` ad on ad.name = v.add_power
		where v.product = %s
		""",
		product,
	)
	return {_combo_key(*row) for row in rows}


def ensure_lens_power(power_type: str, value) -> str | None:
	if value is None:
		return None
	name = lens_power_name(power_type, value)
	if not frappe.db.exists("Lens Power", name):
		frappe.get_doc({"doctype": "Lens Power", "power_type": power_type, "value": value}).insert(
			ignore_permissions=True
		)
	return name


def generate_variants(spec_name: str) -> dict:
	"""Create missing variants. Returns counts."""
	spec = frappe.get_doc("Lens Specification", spec_name)
	combos = build_combinations(spec)
	have = existing_keys(spec.product)
	created = skipped = 0
	for c in combos:
		key = _combo_key(c["SPH"], c["CYL"], c["AXIS"], c["ADD"], c["BC"], c["DIA"], c["COLOR"])
		if key in have:
			skipped += 1
			continue
		frappe.get_doc(
			{
				"doctype": "Product Variant",
				"product": spec.product,
				"sph": ensure_lens_power("SPH", c["SPH"]),
				"cyl": ensure_lens_power("CYL", c["CYL"]),
				"axis": c["AXIS"],
				"add_power": ensure_lens_power("ADD", c["ADD"]),
				"base_curve": c["BC"],
				"diameter": c["DIA"],
				"color": c["COLOR"],
				"is_active": 1,
			}
		).insert()
		have.add(key)
		created += 1
	return {"created": created, "skipped": skipped, "total": len(combos)}


def generate_variants_job(spec_name: str, user: str):
	result = generate_variants(spec_name)
	frappe.publish_realtime(
		"lens_variants_generated", {"spec": spec_name, **result}, user=user, after_commit=True
	)


def ensure_default_variant(product: str):
	"""Solutions and accessories are sold as a single SKU."""
	if frappe.db.exists("Product Variant", {"product": product}):
		return
	frappe.get_doc({"doctype": "Product Variant", "product": product, "is_active": 1}).insert(
		ignore_permissions=True
	)
