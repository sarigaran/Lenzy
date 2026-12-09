"""Phase 3: authentication API, request guard, record/field permissions, audit log."""

from types import SimpleNamespace

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, add_years, now_datetime, today

from lens_commerce import hooks
from lens_commerce.api.utils import require_customer
from lens_commerce.api.v1 import auth
from lens_commerce.security.guard import restrict_website_user_api
from lens_commerce.services import audit
from lens_commerce.tests import factories as f

STRONG_PASSWORD = "Lens!Commerce#2026-Strong"


def make_staff(*roles):
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": f"{f.uid('staff').lower()}@example.com",
			"first_name": "Staff",
			"send_welcome_email": 0,
			"roles": [{"role": r} for r in roles],
		}
	).insert(ignore_permissions=True)
	return user.name


def register(**kw):
	data = {
		"full_name": "Asha Raman",
		"email": f"{f.uid('reg').lower()}@example.com",
		"mobile": f.random_mobile(),
		"password": STRONG_PASSWORD,
		"date_of_birth": add_years(today(), -25),
		"privacy_consent": 1,
		"privacy_policy_version": frappe.db.get_single_value(
			"Lens Commerce Settings", "privacy_policy_version"
		),
	}
	data.update(kw)
	return auth.register(**data)["data"]


class AsUserMixin:
	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()


class TestRegistration(AsUserMixin, IntegrationTestCase):
	def test_register_creates_website_user_and_profile(self):
		out = register()
		profile = frappe.get_doc("Customer Profile", out["customer"])
		user = frappe.get_doc("User", profile.user)
		self.assertEqual(user.user_type, "Website User")
		self.assertIn("Customer", frappe.get_roles(user.name))
		self.assertEqual(profile.privacy_consent_version, "2026-12-v1")
		self.assertFalse(profile.email_verified)
		self.assertTrue(profile.email_verification_hash)
		self.assertTrue(out["email_verification_required"])

	def test_duplicates_rejected(self):
		out = register()
		profile = frappe.get_doc("Customer Profile", out["customer"])
		with self.assertRaises(frappe.DuplicateEntryError):
			register(email=profile.email)
		with self.assertRaises(frappe.DuplicateEntryError):
			register(mobile=profile.mobile)

	def test_input_validation(self):
		with self.assertRaises(frappe.ValidationError):
			register(password="password1")
		with self.assertRaises(frappe.ValidationError):
			register(date_of_birth=add_years(today(), -15))
		with self.assertRaises(frappe.ValidationError):
			register(privacy_consent=0)
		with self.assertRaises(frappe.ValidationError):
			register(privacy_policy_version="old")
		with self.assertRaises(frappe.ValidationError):
			register(mobile="12345")

	def test_email_verification(self):
		customer = register()["customer"]
		token = auth.send_verification_email(customer)
		self.assertTrue(auth.verify_email(token)["data"]["email_verified"])
		self.assertTrue(frappe.db.get_value("Customer Profile", customer, "email_verified"))
		with self.assertRaises(frappe.ValidationError):
			auth.verify_email(token)  # single use

	def test_email_verification_expires(self):
		customer = register()["customer"]
		token = auth.send_verification_email(customer)
		frappe.db.set_value(
			"Customer Profile",
			customer,
			"email_verification_sent_on",
			add_to_date(now_datetime(), hours=-(auth.EMAIL_VERIFICATION_TTL_HOURS + 1)),
		)
		with self.assertRaises(frappe.ValidationError):
			auth.verify_email(token)


class TestLoginRules(AsUserMixin, IntegrationTestCase):
	def test_login_identifier_resolution(self):
		customer = f.make_customer()
		self.assertEqual(auth.resolve_login_user(customer.mobile), customer.user)
		self.assertEqual(auth.resolve_login_user(f"+91 {customer.mobile}"), customer.user)
		self.assertEqual(auth.resolve_login_user(" Someone@Example.com "), "someone@example.com")

	def test_storefront_login_rules(self):
		customer = f.make_customer()
		frappe.get_doc("User", customer.user).add_roles("Customer")
		self.assertEqual(auth.assert_storefront_user(customer.user), customer.name)
		with self.assertRaises(frappe.AuthenticationError):
			auth.assert_storefront_user(make_staff("Order Manager"))  # staff use Desk
		customer.db_set("is_blocked", 1)
		with self.assertRaises(frappe.AuthenticationError):
			auth.assert_storefront_user(customer.user)

	def test_require_customer(self):
		customer = f.make_customer()
		frappe.set_user(customer.user)
		self.assertEqual(require_customer(), customer.name)
		frappe.set_user("Administrator")
		customer.db_set("is_blocked", 1)
		frappe.set_user(customer.user)
		with self.assertRaises(frappe.PermissionError):
			require_customer()
		frappe.set_user("Guest")
		with self.assertRaises(frappe.AuthenticationError):
			require_customer()

	def test_security_settings_applied(self):
		self.assertEqual(frappe.db.get_single_value("System Settings", "enable_password_policy"), 1)
		self.assertEqual(int(frappe.db.get_single_value("System Settings", "minimum_password_score")), 3)


class TestRequestGuard(AsUserMixin, IntegrationTestCase):
	def call_guard(self, user, path):
		frappe.set_user(user)
		previous = getattr(frappe.local, "request", None)
		frappe.local.request = SimpleNamespace(path=path)
		try:
			restrict_website_user_api()
		finally:
			frappe.local.request = previous

	def test_customer_limited_to_lens_api(self):
		customer = f.make_customer()
		frappe.get_doc("User", customer.user).add_roles("Customer")
		for path in (
			"/api/resource/Prescription",
			"/api/v2/document/Sales Order",
			"/api/method/frappe.client.get_list",
			"/api/v2/method/frappe.client.get",
			"/api/method/upload_file",
		):
			with self.assertRaises(frappe.PermissionError, msg=path):
				self.call_guard(customer.user, path)
		self.call_guard(customer.user, "/api/method/lens_commerce.api.v1.auth.me")
		self.call_guard(customer.user, "/api/method/logout")

	def test_staff_and_guest_not_blocked_by_guard(self):
		self.call_guard(make_staff("Order Manager"), "/api/resource/Sales Order")
		self.call_guard("Guest", "/api/method/lens_commerce.api.v1.auth.login")


class TestDocPermissions(AsUserMixin, IntegrationTestCase):
	def test_customer_has_no_doctype_access(self):
		so = f.make_sales_order()
		customer_user = frappe.db.get_value("Customer Profile", so.customer, "user")
		rx = frappe.get_doc(
			{
				"doctype": "Prescription",
				"customer": so.customer,
				"patient_name": "Self",
				"prescription_date": add_days(today(), -1),
				"od_sph": -2.0,
			}
		).insert()
		for doctype, name in (("Sales Order", so.name), ("Prescription", rx.name)):
			self.assertFalse(frappe.has_permission(doctype, "read", name, user=customer_user))

	def test_prescription_access_by_role(self):
		rx = frappe.get_doc(
			{
				"doctype": "Prescription",
				"customer": f.make_customer().name,
				"patient_name": "Self",
				"prescription_date": add_days(today(), -1),
				"od_sph": -2.0,
			}
		).insert()
		optometrist = make_staff("Optometrist")
		for denied in ("Support Agent", "Order Manager", "Finance", "Catalog Manager"):
			self.assertFalse(
				frappe.has_permission("Prescription", "read", rx.name, user=make_staff(denied)), denied
			)
		self.assertTrue(frappe.has_permission("Prescription", "read", rx.name, user=optometrist))
		frappe.set_user(optometrist)
		self.assertTrue(frappe.get_doc("Prescription", rx.name).has_permlevel_access_to("od_sph"))

	def test_field_level_restrictions(self):
		so = f.make_sales_order()
		frappe.set_user(make_staff("Support Agent"))
		doc = frappe.get_doc("Sales Order", so.name)
		self.assertTrue(frappe.has_permission("Sales Order", "read", so.name))
		self.assertFalse(doc.has_permlevel_access_to("internal_notes"))
		frappe.set_user(make_staff("Order Manager"))
		self.assertTrue(frappe.get_doc("Sales Order", so.name).has_permlevel_access_to("internal_notes"))


class TestSupplierScoping(AsUserMixin, IntegrationTestCase):
	def make_po(self, supplier):
		variant = f.make_variant(f.make_lens_product().name)
		return frappe.get_doc(
			{
				"doctype": "Purchase Order",
				"supplier": supplier,
				"po_type": "Stock Replenishment",
				"ship_to_type": "Warehouse",
				"ship_to_warehouse": "Main Warehouse",
				"items": [{"product_variant": variant.name, "qty": 5, "unit_cost": 500}],
			}
		).insert()

	def test_supplier_user_sees_only_own_records(self):
		portal_user = make_staff()  # plain System User, gets Supplier User role from Supplier
		supplier_a = f.make_supplier(portal_users=[{"user": portal_user}])
		supplier_b = f.make_supplier()
		self.assertIn("Supplier User", frappe.get_roles(portal_user))
		po_a, po_b = self.make_po(supplier_a.name), self.make_po(supplier_b.name)

		frappe.set_user(portal_user)
		visible = set(frappe.get_list("Purchase Order", pluck="name"))
		self.assertIn(po_a.name, visible)
		self.assertNotIn(po_b.name, visible)
		self.assertTrue(frappe.has_permission("Purchase Order", "read", po_a.name))
		self.assertFalse(frappe.has_permission("Purchase Order", "read", po_b.name))
		self.assertEqual(set(frappe.get_list("Supplier", pluck="name")), {supplier_a.name})

	def test_supplier_user_without_supplier_sees_nothing(self):
		user = make_staff("Supplier User")
		self.make_po(f.make_supplier().name)
		frappe.set_user(user)
		self.assertEqual(frappe.get_list("Purchase Order", pluck="name"), [])

	def test_portal_user_cannot_belong_to_two_suppliers(self):
		user = make_staff()
		f.make_supplier(portal_users=[{"user": user}])
		with self.assertRaises(frappe.ValidationError):
			f.make_supplier(portal_users=[{"user": user}])


class TestAuditLog(AsUserMixin, IntegrationTestCase):
	def logs(self, doctype, name):
		return frappe.get_all(
			"Audit Log",
			filters={"reference_doctype": doctype, "reference_name": name},
			fields=["action", "changes"],
			order_by="creation asc",
		)

	def test_hooks_cover_audited_doctypes(self):
		self.assertEqual(set(hooks._AUDITED), set(audit.AUDITED_DOCTYPES))

	def test_create_update_submit_logged(self):
		so = f.make_sales_order()
		so.customer_notes = "Leave at reception"
		so.save()
		so.submit()
		actions = [log.action for log in self.logs("Sales Order", so.name)]
		self.assertEqual(actions[:3], ["Create", "Update", "Submit"])
		update = frappe.parse_json(self.logs("Sales Order", so.name)[1].changes)
		self.assertIn({"field": "customer_notes", "from": None, "to": "Leave at reception"}, update)

	def test_sensitive_values_masked(self):
		rx = frappe.get_doc(
			{
				"doctype": "Prescription",
				"customer": f.make_customer().name,
				"patient_name": "Self",
				"prescription_date": add_days(today(), -1),
				"od_sph": -2.0,
			}
		).insert()
		rx.od_sph = -2.25
		rx.save()
		update = next(log for log in self.logs("Prescription", rx.name) if log.action == "Update")
		self.assertIn({"field": "od_sph", "masked": True}, frappe.parse_json(update.changes))
		self.assertNotIn("-2.25", update.changes)

	def test_prescription_view_logged(self):
		rx = frappe.get_doc(
			{
				"doctype": "Prescription",
				"customer": f.make_customer().name,
				"patient_name": "Self",
				"prescription_date": add_days(today(), -1),
				"od_sph": -2.0,
			}
		).insert()
		rx.run_method("onload")
		self.assertIn("View Sensitive", [log.action for log in self.logs("Prescription", rx.name)])

	def test_audit_log_immutable(self):
		audit.log("Export", remarks="test")
		entry = frappe.get_last_doc("Audit Log")
		entry.remarks = "tampered"
		with self.assertRaises(frappe.ValidationError):
			entry.save()
		with self.assertRaises(frappe.ValidationError):
			entry.delete()
