app_name = "lens_commerce"
app_title = "Lens Commerce"
app_publisher = "Lens Commerce"
app_description = "Contact lens e-commerce backend for India"
app_email = "dev@lenscommerce.local"
app_license = "mit"
app_logo_url = "/assets/lens_commerce/images/lens-commerce-logo.svg"
app_home = "/desk/lens-commerce"

# Apps screen (desk home) tile
add_to_apps_screen = [
	{
		"name": app_name,
		"logo": app_logo_url,
		"title": app_title,
		"route": app_home,
		"has_permission": "lens_commerce.permissions.check_app_permission",
	}
]

required_apps = ["frappe"]

# Installation
# ------------
# before_install runs before DocTypes are synced, so roles referenced in
# DocType permissions exist when the DocType JSON is imported.
before_install = "lens_commerce.install.before_install"
after_install = "lens_commerce.install.after_install"
after_migrate = ["lens_commerce.install.after_migrate"]

# Request guards
# --------------
# Website Users (customers) may only reach the curated lens_commerce API.
before_request = ["lens_commerce.security.guard.restrict_website_user_api"]

# Session events -> Audit Log
on_login = "lens_commerce.services.audit.on_login"
on_logout = "lens_commerce.services.audit.on_logout"

# Record-level permissions
# ------------------------
# Customers have no DocType permissions (API-only access). Supplier portal users
# are restricted to their own supplier's records.
permission_query_conditions = {
	"Supplier": "lens_commerce.permissions.supplier_doc_query",
	"Supplier Product": "lens_commerce.permissions.supplier_product_query",
	"Purchase Order": "lens_commerce.permissions.purchase_order_query",
	"Fulfilment": "lens_commerce.permissions.fulfilment_query",
	"Shipment": "lens_commerce.permissions.shipment_query",
	"Sales Order": "lens_commerce.permissions.sales_order_query",
}

has_permission = {
	"Supplier": "lens_commerce.permissions.supplier_has_permission",
	"Supplier Product": "lens_commerce.permissions.supplier_has_permission",
	"Purchase Order": "lens_commerce.permissions.supplier_has_permission",
	"Fulfilment": "lens_commerce.permissions.supplier_has_permission",
	"Shipment": "lens_commerce.permissions.supplier_has_permission",
	"Sales Order": "lens_commerce.permissions.sales_order_has_permission",
}

# Audit log
# ---------
# Kept in sync with lens_commerce.services.audit.AUDITED_DOCTYPES (asserted in tests).
_AUDITED = (
	"Lens Commerce Settings",
	"Customer Profile",
	"Customer Address",
	"Product",
	"Product Variant",
	"Supplier",
	"Supplier Product",
	"Stock Batch",
	"Prescription",
	"Prescription Verification",
	"Sales Order",
	"Purchase Order",
	"Fulfilment",
	"Shipment",
	"Payment Record",
	"Return Request",
	"Refund Record",
	"Coupon",
)
_AUDIT_HANDLER = "lens_commerce.services.audit.on_doc_event"

doc_events = {
	doctype: {
		event: [_AUDIT_HANDLER]
		for event in ("on_update", "on_submit", "on_cancel", "on_trash", "on_update_after_submit")
	}
	for doctype in _AUDITED
}

# Storefront cache revalidation (Next.js revalidateTag)
_REVALIDATE_HANDLER = "lens_commerce.services.storefront.on_catalog_change"
for _doctype in ("Product", "Product Variant", "Brand", "Product Category", "Review"):
	for _event in ("on_update", "on_trash"):
		doc_events.setdefault(_doctype, {}).setdefault(_event, []).append(_REVALIDATE_HANDLER)

# Scheduler
# ---------
scheduler_events = {
	"daily": [
		"lens_commerce.services.rx_verification.expire_prescriptions",
		"lens_commerce.services.inventory.expire_batches",
	],
	"hourly": ["lens_commerce.services.purchasing.send_sla_alerts"],
	"weekly": ["lens_commerce.services.inventory.ledger_check_job"],
	"cron": {"*/10 * * * *": ["lens_commerce.services.fulfilment.route_waiting_orders"]},
}
