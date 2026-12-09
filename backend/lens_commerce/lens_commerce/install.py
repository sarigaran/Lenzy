"""Install / migrate hooks. Everything here must be idempotent."""

import frappe

# (role name, desk_access)
ROLES: list[tuple[str, int]] = [
	("Customer", 0),
	("Lens Admin", 1),
	("Catalog Manager", 1),
	("Order Manager", 1),
	("Purchase Manager", 1),
	("Inventory Manager", 1),
	("Optometrist", 1),
	("Support Agent", 1),
	("Finance", 1),
	("Supplier User", 1),
	("Auditor", 1),
]

SETTINGS_DEFAULTS = {
	"min_shelf_life_days": 180,
	"rx_validity_months": 12,
	"rx_required_mode": "All Lens Orders",
	"free_shipping_threshold": 999,
	"default_shipping_charge": 79,
	"cod_enabled": 1,
	"cod_max_order_value": 10000,
	"cod_charge": 49,
	"return_window_days": 7,
	"reservation_timeout_minutes": 30,
	"allow_direct_supplier_shipping": 1,
	"active_payment_gateway": "Manual",
	"min_customer_age": 18,
	"privacy_policy_version": "2026-12-v1",
	"storefront_url": "http://localhost:3000",
}

STAFF_ROLES_2FA = [r for r, desk in ROLES if desk]

SECURITY_SETTINGS = {
	"enable_password_policy": 1,
	"minimum_password_score": "3",
	"allow_consecutive_login_attempts": 5,
	"allow_login_after_fail": 300,
	"logout_on_password_reset": 1,
}


WAREHOUSES = [
	{"warehouse_name": "Main Warehouse", "warehouse_type": "Business", "is_sellable": 1},
	{"warehouse_name": "Returns Warehouse", "warehouse_type": "Quarantine", "is_sellable": 0},
	{"warehouse_name": "Quarantine", "warehouse_type": "Quarantine", "is_sellable": 0},
]

ROOT_CATEGORY = "All Categories"
CATEGORIES = [
	"Daily Disposable",
	"Bi-weekly",
	"Monthly",
	"Toric",
	"Multifocal",
	"Coloured",
	"Solutions & Care",
	"Accessories",
]


def before_install():
	create_roles()


def after_install():
	create_roles()
	apply_settings_defaults()
	apply_security_settings()
	seed_master_data()


def after_migrate():
	create_roles()
	apply_settings_defaults()
	apply_security_settings()
	seed_master_data()


def apply_security_settings():
	"""Password policy + lockout always on. Staff 2FA is switched on by site config
	`lens_enforce_staff_2fa: 1` (production), so local dev logins are not blocked."""
	system_settings = frappe.get_single("System Settings")
	changed = False
	for field, value in SECURITY_SETTINGS.items():
		if str(system_settings.get(field)) != str(value):
			system_settings.set(field, value)
			changed = True
	enforce_2fa = frappe.utils.cint(frappe.conf.get("lens_enforce_staff_2fa"))
	if enforce_2fa and not system_settings.enable_two_factor_auth:
		system_settings.enable_two_factor_auth = 1
		system_settings.two_factor_method = system_settings.two_factor_method or "OTP App"
		changed = True
	if changed:
		system_settings.flags.ignore_mandatory = True
		system_settings.save(ignore_permissions=True)
	for role in STAFF_ROLES_2FA:
		if frappe.db.get_value("Role", role, "two_factor_auth") != enforce_2fa:
			frappe.db.set_value("Role", role, "two_factor_auth", enforce_2fa)


def seed_master_data():
	seed_lens_powers()
	seed_warehouses()
	seed_categories()


def lens_power_seed_values() -> dict[str, list[float]]:
	"""SPH -20..+10 (0.25 to ±6.00, then 0.50), CYL -0.25..-6.00, ADD +0.25..+4.00."""
	sph = []
	v = -2000
	while v <= 1000:
		sph.append(v / 100)
		v += 25 if -600 <= v < 600 else 50
	cyl = [-x / 100 for x in range(25, 601, 25)]
	add = [x / 100 for x in range(25, 401, 25)]
	return {"SPH": sph, "CYL": cyl, "ADD": add}


def seed_lens_powers():
	from lens_commerce.product_catalog.doctype.lens_power.lens_power import lens_power_name

	existing = set(frappe.get_all("Lens Power", pluck="name"))
	for power_type, values in lens_power_seed_values().items():
		for value in values:
			if lens_power_name(power_type, value) in existing:
				continue
			frappe.get_doc({"doctype": "Lens Power", "power_type": power_type, "value": value}).insert(
				ignore_permissions=True
			)


def seed_warehouses():
	for wh in WAREHOUSES:
		if not frappe.db.exists("Warehouse", wh["warehouse_name"]):
			frappe.get_doc({"doctype": "Warehouse", **wh}).insert(ignore_permissions=True)


def seed_categories():
	if not frappe.db.exists("Product Category", ROOT_CATEGORY):
		frappe.get_doc({"doctype": "Product Category", "category_name": ROOT_CATEGORY, "is_group": 1}).insert(
			ignore_permissions=True
		)
	for i, name in enumerate(CATEGORIES, start=1):
		if not frappe.db.exists("Product Category", name):
			frappe.get_doc(
				{
					"doctype": "Product Category",
					"category_name": name,
					"parent_product_category": ROOT_CATEGORY,
					"sort_order": i,
				}
			).insert(ignore_permissions=True)


def create_roles():
	for role_name, desk_access in ROLES:
		if frappe.db.exists("Role", role_name):
			continue
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": role_name,
				"desk_access": desk_access,
			}
		).insert(ignore_permissions=True)


def apply_settings_defaults():
	"""Fill only empty settings so re-running never overwrites admin changes."""
	settings = frappe.get_single("Lens Commerce Settings")
	changed = False
	for field, value in SETTINGS_DEFAULTS.items():
		if not settings.get(field):
			settings.set(field, value)
			changed = True
	if changed:
		settings.flags.ignore_mandatory = True
		settings.save(ignore_permissions=True)
