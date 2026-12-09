"""Read-side catalogue queries for the storefront.

Guest-facing, so queries bypass DocType permissions and always restrict to published,
active records. All user input reaches SQL as bound parameters; sort keys are allow-listed.
"""

from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.utils import cint, flt

from lens_commerce.product_catalog.doctype.lens_power.lens_power import lens_power_name
from lens_commerce.utils.common import format_power

OWN_STOCK_DELIVERY_DAYS = 3
SUPPLIER_SHIPPING_DAYS = 3
DEFAULT_SUPPLIER_LEAD_DAYS = 5

SORTS = {
	"popular": "p.is_featured desc, p.review_count desc, p.avg_rating desc, p.published_on desc",
	"price_asc": "p.selling_price asc, p.name asc",
	"price_desc": "p.selling_price desc, p.name asc",
	"newest": "p.published_on desc",
	"rating": "p.avg_rating desc, p.review_count desc",
}

LENS_TYPES = ("Spherical", "Toric", "Multifocal", "Coloured", "Plano Cosmetic")
SCHEDULES = ("Daily", "Bi-weekly", "Monthly", "Quarterly", "Yearly")

# availability of a variant row aliased `v`: own sellable stock, or an eligible supplier
VARIANT_AVAILABLE_SQL = """(
	exists (
		select 1 from `tabInventory` inv
		join `tabWarehouse` w on w.name = inv.warehouse
		where inv.product_variant = v.name and inv.available_qty > 0
			and w.is_sellable = 1 and w.is_active = 1
	)
	or exists (
		select 1 from `tabSupplier Product` sp
		join `tabSupplier` s on s.name = sp.supplier
		where sp.product = v.product
			and (sp.product_variant = v.name or ifnull(sp.product_variant, '') = '')
			and sp.is_active = 1 and sp.availability_status in ('In Stock', 'Limited')
			and s.is_active = 1 and s.license_valid_till >= curdate()
	)
)"""

PRODUCT_IN_STOCK_SQL = f"""exists (
	select 1 from `tabProduct Variant` v
	where v.product = p.name and v.is_active = 1 and {VARIANT_AVAILABLE_SQL}
)"""

PRIMARY_IMAGE_SQL = """(
	select pi.image from `tabProduct Image` pi
	where pi.parent = p.name and pi.parenttype = 'Product'
	order by pi.is_primary desc, pi.idx asc limit 1
)"""


@dataclass
class ProductQuery:
	category: str | None = None
	brands: list[str] = field(default_factory=list)
	lens_types: list[str] = field(default_factory=list)
	schedules: list[str] = field(default_factory=list)
	price_min: float | None = None
	price_max: float | None = None
	sph: float | None = None
	cyl: float | None = None
	add: float | None = None
	bc: list[float] = field(default_factory=list)
	dia: list[float] = field(default_factory=list)
	in_stock: bool = False
	q: str | None = None
	sort: str = "popular"


def _as_list(value) -> list:
	if value in (None, ""):
		return []
	if isinstance(value, str):
		if value.startswith("["):
			return list(frappe.parse_json(value))
		return [v.strip() for v in value.split(",") if v.strip()]
	return list(value)


def _opt_float(value):
	return None if value in (None, "") else flt(value, 2)


def parse_query(**kw) -> ProductQuery:
	sort = kw.get("sort") or "popular"
	if sort not in SORTS:
		frappe.throw(_("Unknown sort {0}").format(sort))
	return ProductQuery(
		category=kw.get("category") or None,
		brands=_as_list(kw.get("brand")),
		lens_types=[v for v in _as_list(kw.get("lens_type")) if v in LENS_TYPES],
		schedules=[v for v in _as_list(kw.get("replacement_schedule")) if v in SCHEDULES],
		price_min=_opt_float(kw.get("price_min")),
		price_max=_opt_float(kw.get("price_max")),
		sph=_opt_float(kw.get("sph")),
		cyl=_opt_float(kw.get("cyl")),
		add=_opt_float(kw.get("add")),
		bc=[flt(v, 2) for v in _as_list(kw.get("bc"))],
		dia=[flt(v, 2) for v in _as_list(kw.get("dia"))],
		in_stock=bool(cint(kw.get("in_stock"))),
		q=(kw.get("q") or "").strip()[:100] or None,
		sort=sort,
	)


def _variant_exists(condition: str) -> str:
	return f"exists (select 1 from `tabProduct Variant` v where v.product = p.name and v.is_active = 1 and {condition})"


def build_filters(query: ProductQuery) -> dict[str, tuple[str, dict]]:
	"""Filter name -> (SQL clause, params). Facets exclude their own filter."""
	f: dict[str, tuple[str, dict]] = {}
	if query.category:
		cat = frappe.db.get_value(
			"Product Category", {"slug": query.category, "is_active": 1}, ["lft", "rgt"], as_dict=True
		)
		if not cat:
			frappe.throw(_("Category not found"), frappe.DoesNotExistError)
		f["category"] = (
			"p.category in (select name from `tabProduct Category` where lft >= %(cat_lft)s and rgt <= %(cat_rgt)s)",
			{"cat_lft": cat.lft, "cat_rgt": cat.rgt},
		)
	if query.brands:
		f["brand"] = ("b.slug in %(brands)s", {"brands": tuple(query.brands)})
	if query.lens_types:
		f["lens_type"] = ("p.lens_type in %(lens_types)s", {"lens_types": tuple(query.lens_types)})
	if query.schedules:
		f["replacement_schedule"] = (
			"p.replacement_schedule in %(schedules)s",
			{"schedules": tuple(query.schedules)},
		)
	price = []
	params = {}
	if query.price_min is not None:
		price.append("p.selling_price >= %(price_min)s")
		params["price_min"] = query.price_min
	if query.price_max is not None:
		price.append("p.selling_price <= %(price_max)s")
		params["price_max"] = query.price_max
	if price:
		f["price"] = (" and ".join(price), params)
	for key, power_type in (("sph", "SPH"), ("cyl", "CYL"), ("add", "ADD")):
		value = getattr(query, key)
		if value is not None:
			column = "add_power" if key == "add" else key
			f[key] = (_variant_exists(f"v.{column} = %({key})s"), {key: lens_power_name(power_type, value)})
	if query.bc:
		f["bc"] = (_variant_exists("round(v.base_curve, 2) in %(bc)s"), {"bc": tuple(query.bc)})
	if query.dia:
		f["dia"] = (_variant_exists("round(v.diameter, 2) in %(dia)s"), {"dia": tuple(query.dia)})
	if query.in_stock:
		f["in_stock"] = (PRODUCT_IN_STOCK_SQL, {})
	if query.q:
		like = "%" + query.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
		f["q"] = (
			"(p.product_name like %(q)s or b.brand_name like %(q)s or p.short_description like %(q)s)",
			{"q": like},
		)
	return f


def _where(filters: dict, exclude: str | None = None) -> tuple[str, dict]:
	clauses = ["p.is_published = 1", "b.is_active = 1"]
	params: dict = {}
	for name, (clause, p) in filters.items():
		if name == exclude:
			continue
		clauses.append(clause)
		params.update(p)
	return " and ".join(clauses), params


FROM = "from `tabProduct` p join `tabBrand` b on b.name = p.brand"


def list_products(query: ProductQuery, page: int, page_size: int) -> tuple[list[dict], int]:
	filters = build_filters(query)
	where, params = _where(filters)
	total = frappe.db.sql(f"select count(*) {FROM} where {where}", params)[0][0]
	rows = frappe.db.sql(
		f"""
		select p.name, p.slug, p.product_name, p.brand, b.slug as brand_slug, p.category,
			p.product_type, p.lens_type, p.replacement_schedule, p.pack_size, p.mrp, p.selling_price,
			p.avg_rating, p.review_count, p.is_featured, p.requires_prescription,
			{PRIMARY_IMAGE_SQL} as image,
			{PRODUCT_IN_STOCK_SQL} as in_stock
		{FROM}
		where {where}
		order by {SORTS[query.sort]}
		limit %(limit)s offset %(offset)s
		""",
		{**params, "limit": page_size, "offset": (page - 1) * page_size},
		as_dict=True,
	)
	return [product_card(r) for r in rows], cint(total)


def product_card(r) -> dict:
	mrp, price = flt(r.mrp), flt(r.selling_price)
	return {
		"id": r.name,
		"slug": r.slug,
		"name": r.product_name,
		"brand": {"name": r.brand, "slug": r.brand_slug},
		"category": r.category,
		"product_type": r.product_type,
		"lens_type": r.lens_type,
		"replacement_schedule": r.replacement_schedule,
		"pack_size": r.pack_size,
		"mrp": mrp,
		"price": price,
		"discount_pct": round((mrp - price) / mrp * 100) if mrp else 0,
		"image": r.image,
		"rating": flt(r.avg_rating, 1),
		"review_count": cint(r.review_count),
		"in_stock": bool(r.in_stock),
		"requires_prescription": bool(r.requires_prescription),
	}


def get_facets(query: ProductQuery) -> dict:
	filters = build_filters(query)

	def grouped(column: str, exclude: str, join: str = ""):
		where, params = _where(filters, exclude)
		return frappe.db.sql(
			f"select {column} as value, count(distinct p.name) as count {FROM} {join} where {where} "
			f"group by {column} having value is not null and value != '' order by count desc",
			params,
			as_dict=True,
		)

	variant_join = "join `tabProduct Variant` v on v.product = p.name and v.is_active = 1"
	brand_where, brand_params = _where(filters, "brand")
	brands = frappe.db.sql(
		f"""select b.slug as value, b.brand_name as label, count(distinct p.name) as count {FROM}
		where {brand_where} group by b.slug, b.brand_name order by b.brand_name""",
		brand_params,
		as_dict=True,
	)
	price_where, price_params = _where(filters, "price")
	price = frappe.db.sql(
		f"select min(p.selling_price), max(p.selling_price) {FROM} where {price_where}", price_params
	)[0]
	stock_where, stock_params = _where(filters, "in_stock")
	in_stock_count = frappe.db.sql(
		f"select count(*) {FROM} where {stock_where} and {PRODUCT_IN_STOCK_SQL}", stock_params
	)[0][0]
	return {
		"brands": brands,
		"lens_types": grouped("p.lens_type", "lens_type"),
		"replacement_schedules": grouped("p.replacement_schedule", "replacement_schedule"),
		"base_curves": [
			{"value": flt(r.value, 2), "count": r.count}
			for r in grouped("round(v.base_curve, 2)", "bc", variant_join)
		],
		"diameters": [
			{"value": flt(r.value, 2), "count": r.count}
			for r in grouped("round(v.diameter, 2)", "dia", variant_join)
		],
		"price": {"min": flt(price[0]), "max": flt(price[1])},
		"in_stock": cint(in_stock_count),
	}


# ---------------------------------------------------------------- product detail
def get_published_product_name(slug: str) -> str:
	name = frappe.db.get_value("Product", {"slug": slug, "is_published": 1}, "name")
	if not name:
		frappe.throw(_("Product not found"), frappe.DoesNotExistError)
	return name


def get_product_detail(slug: str) -> dict:
	name = get_published_product_name(slug)
	p = frappe.get_doc("Product", name)
	brand = frappe.db.get_value("Brand", p.brand, ["brand_name", "slug", "logo"], as_dict=True)
	spec = None
	if p.lens_specification:
		s = frappe.db.get_value(
			"Lens Specification",
			p.lens_specification,
			[
				"material",
				"water_content_pct",
				"dk_t",
				"center_thickness_mm",
				"wear_modality",
				"uv_protection",
				"tint",
			],
			as_dict=True,
		)
		spec = {k: v for k, v in s.items() if v not in (None, "", 0)}
	card = product_card(
		frappe._dict(
			name=p.name,
			slug=p.slug,
			product_name=p.product_name,
			brand=p.brand,
			brand_slug=brand.slug,
			category=p.category,
			product_type=p.product_type,
			lens_type=p.lens_type,
			replacement_schedule=p.replacement_schedule,
			pack_size=p.pack_size,
			mrp=p.mrp,
			selling_price=p.selling_price,
			avg_rating=p.avg_rating,
			review_count=p.review_count,
			requires_prescription=p.requires_prescription,
			image=next((i.image for i in p.images if i.is_primary), p.images[0].image if p.images else None),
			in_stock=frappe.db.sql(
				f"select {PRODUCT_IN_STOCK_SQL} from `tabProduct` p where p.name = %s", name
			)[0][0],
		)
	)
	return {
		**card,
		"brand": {"name": brand.brand_name, "slug": brand.slug, "logo": brand.logo},
		"images": [{"url": i.image, "alt": i.alt_text or p.product_name} for i in p.images],
		"short_description": p.short_description,
		"description": p.description,
		"specification": spec,
		"options": get_variant_options(name),
		"seo": {
			"title": p.seo_title or p.product_name,
			"description": p.seo_description or p.short_description,
		},
		# Legal Metrology / CDSCO declarations shown on the product page
		"declarations": {
			"manufacturer": p.manufacturer_name,
			"manufacturer_address": p.manufacturer_address,
			"importer": p.importer_name,
			"importer_address": p.importer_address,
			"country_of_origin": p.country_of_origin,
			"device_license_no": p.device_license_no,
			"net_quantity": f"{p.pack_size} lenses"
			if p.product_type == "Contact Lens" and p.pack_size
			else None,
			"mrp_inclusive_of_taxes": flt(p.mrp),
		},
		"related": related_products(p),
	}


def related_products(p, limit: int = 4) -> list[dict]:
	rows = frappe.db.sql(
		f"""
		select p.name, p.slug, p.product_name, p.brand, b.slug as brand_slug, p.category, p.product_type,
			p.lens_type, p.replacement_schedule, p.pack_size, p.mrp, p.selling_price, p.avg_rating,
			p.review_count, p.requires_prescription, {PRIMARY_IMAGE_SQL} as image, {PRODUCT_IN_STOCK_SQL} as in_stock
		{FROM}
		where p.is_published = 1 and b.is_active = 1 and p.name != %(name)s
			and (p.category = %(category)s or p.brand = %(brand)s)
		order by (p.category = %(category)s) desc, p.review_count desc
		limit %(limit)s
		""",
		{"name": p.name, "category": p.category, "brand": p.brand, "limit": limit},
		as_dict=True,
	)
	return [product_card(r) for r in rows]


def get_variant_options(product: str) -> dict:
	"""Distinct selectable values across active variants (drives the lens configurator)."""
	rows = frappe.db.sql(
		"""
		select sph.value as sph, cyl.value as cyl, v.axis, ad.value as `add`, v.base_curve, v.diameter, v.color
		from `tabProduct Variant` v
		left join `tabLens Power` sph on sph.name = v.sph
		left join `tabLens Power` cyl on cyl.name = v.cyl
		left join `tabLens Power` ad on ad.name = v.add_power
		where v.product = %s and v.is_active = 1
		""",
		product,
		as_dict=True,
	)

	def distinct(key, cast=flt):
		# SPH 0.00 (plano) is a real power; for every other parameter 0/empty means "not used"
		if key == "sph":
			return sorted({cast(r[key]) for r in rows if r[key] is not None})
		return sorted({cast(r[key]) for r in rows if r[key] not in (None, "", 0)})

	return {
		"sph": [{"value": v, "label": format_power(v)} for v in distinct("sph")],
		"cyl": [{"value": v, "label": format_power(v)} for v in distinct("cyl")],
		"axis": distinct("axis", cint),
		"add": [{"value": v, "label": format_power(v)} for v in distinct("add")],
		"base_curve": distinct("base_curve"),
		"diameter": distinct("diameter"),
		"color": sorted({r.color for r in rows if r.color}),
		"variant_count": len(rows),
	}


def resolve_variant(product_slug: str, **params) -> dict:
	"""Exact match on every lens parameter. Missing params must be absent on the variant too."""
	product = get_published_product_name(product_slug)

	def opt(key):
		value = params.get(key)
		return None if value in (None, "") else flt(value, 2)

	row = frappe.db.sql(
		"""
		select v.name from `tabProduct Variant` v
		left join `tabLens Power` sph on sph.name = v.sph
		left join `tabLens Power` cyl on cyl.name = v.cyl
		left join `tabLens Power` ad on ad.name = v.add_power
		where v.product = %(product)s and v.is_active = 1
			and sph.value <=> %(sph)s and cyl.value <=> %(cyl)s and ad.value <=> %(add)s
			and ifnull(v.axis, 0) = %(axis)s
			and round(ifnull(v.base_curve, 0), 2) = %(bc)s
			and round(ifnull(v.diameter, 0), 2) = %(dia)s
			and ifnull(v.color, '') = %(color)s
		limit 1
		""",
		{
			"product": product,
			"sph": opt("sph"),
			"cyl": opt("cyl"),
			"add": opt("add"),
			"axis": cint(params.get("axis")),
			"bc": opt("bc") or 0,
			"dia": opt("dia") or 0,
			"color": (params.get("color") or "").strip(),
		},
	)
	if not row:
		frappe.throw(_("This combination is not available"), frappe.DoesNotExistError)
	return variant_offer(row[0][0])


def variant_offer(variant: str) -> dict:
	from lens_commerce.services.pricing import get_unit_price

	price = get_unit_price(variant)
	own_stock = cint(
		frappe.db.sql(
			"""select coalesce(sum(inv.available_qty), 0) from `tabInventory` inv
			join `tabWarehouse` w on w.name = inv.warehouse
			where inv.product_variant = %s and w.is_sellable = 1 and w.is_active = 1""",
			variant,
		)[0][0]
	)
	supplier_lead = None
	if not own_stock:
		row = frappe.db.sql(
			"""
			select min(coalesce(nullif(sp.lead_time_days, 0), nullif(s.default_lead_time_days, 0), %(default)s))
			from `tabSupplier Product` sp
			join `tabSupplier` s on s.name = sp.supplier
			join `tabProduct Variant` v on v.name = %(variant)s
			where sp.product = v.product
				and (sp.product_variant = v.name or ifnull(sp.product_variant, '') = '')
				and sp.is_active = 1 and sp.availability_status in ('In Stock', 'Limited')
				and s.is_active = 1 and s.license_valid_till >= curdate()
			""",
			{"variant": variant, "default": DEFAULT_SUPPLIER_LEAD_DAYS},
		)
		supplier_lead = row[0][0] if row and row[0][0] is not None else None
	in_stock = bool(own_stock) or supplier_lead is not None
	eta = (
		OWN_STOCK_DELIVERY_DAYS
		if own_stock
		else (cint(supplier_lead) + SUPPLIER_SHIPPING_DAYS if in_stock else None)
	)
	sku = frappe.db.get_value("Product Variant", variant, "sku")
	return {
		"variant": variant,
		"sku": sku,
		"mrp": price.mrp,
		"price": price.selling_price,
		"in_stock": in_stock,
		"eta_days": eta,
		"max_qty": 20,
	}


# ---------------------------------------------------------------- brands & categories
def list_brands() -> list[dict]:
	return frappe.db.sql(
		"""
		select b.brand_name as name, b.slug, b.logo, b.country_of_origin,
			(select count(*) from `tabProduct` p where p.brand = b.name and p.is_published = 1) as product_count
		from `tabBrand` b where b.is_active = 1
		order by b.sort_order asc, b.brand_name asc
		""",
		as_dict=True,
	)


def get_brand(slug: str) -> dict:
	b = frappe.db.get_value(
		"Brand",
		{"slug": slug, "is_active": 1},
		["brand_name", "slug", "logo", "description", "manufacturer_name", "country_of_origin"],
		as_dict=True,
	)
	if not b:
		frappe.throw(_("Brand not found"), frappe.DoesNotExistError)
	return {
		"name": b.brand_name,
		"slug": b.slug,
		"logo": b.logo,
		"description": b.description,
		"manufacturer": b.manufacturer_name,
		"country_of_origin": b.country_of_origin,
	}


def category_tree() -> list[dict]:
	rows = frappe.db.sql(
		"""
		select c.name, c.category_name, c.slug, c.parent_product_category as parent, c.image, c.is_group,
			c.lft, c.rgt,
			(select count(*) from `tabProduct` p
				join `tabProduct Category` pc on pc.name = p.category
				where p.is_published = 1 and pc.lft >= c.lft and pc.rgt <= c.rgt) as product_count
		from `tabProduct Category` c where c.is_active = 1
		order by c.lft
		""",
		as_dict=True,
	)
	nodes = {
		r.name: {
			"name": r.category_name,
			"slug": r.slug,
			"image": r.image,
			"product_count": cint(r.product_count),
			"children": [],
		}
		for r in rows
	}
	roots = []
	for r in rows:
		node = nodes[r.name]
		(nodes[r.parent]["children"] if r.parent in nodes else roots).append(node)
	return roots


def search_suggest(q: str, limit: int = 8) -> dict:
	q = (q or "").strip()[:100]
	if len(q) < 2:
		return {"products": [], "brands": []}
	products, _total = list_products(ProductQuery(q=q), 1, limit)
	like = "%" + q.replace("%", "\\%").replace("_", "\\_") + "%"
	brands = frappe.db.sql(
		"select brand_name as name, slug from `tabBrand` where is_active = 1 and brand_name like %s limit 5",
		like,
		as_dict=True,
	)
	return {
		"products": [{k: p[k] for k in ("slug", "name", "image", "price")} for p in products],
		"brands": brands,
	}


def home() -> dict:
	featured, _ = list_products(ProductQuery(sort="popular"), 1, 8)
	newest, _ = list_products(ProductQuery(sort="newest"), 1, 8)
	top_rated, _ = list_products(ProductQuery(sort="rating"), 1, 8)
	return {
		"featured": [p for p in featured if p["in_stock"]] or featured,
		"new_arrivals": newest,
		"top_rated": [p for p in top_rated if p["review_count"]],
		"brands": [b for b in list_brands() if b.product_count][:12],
		"categories": category_tree(),
	}
