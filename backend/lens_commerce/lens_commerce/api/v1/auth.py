"""Customer authentication API.

All endpoints are reached through the Next.js BFF. Staff and supplier users cannot use
the storefront login (they use Desk with 2FA).
"""

from urllib.parse import parse_qs, urlparse

import frappe
from frappe import _
from frappe.core.doctype.user.user import test_password_strength
from frappe.core.doctype.user.user import update_password as frappe_update_password
from frappe.rate_limiter import rate_limit
from frappe.utils import add_years, getdate, now_datetime, time_diff_in_hours, today, validate_email_address
from frappe.utils.data import sha256_hash

from lens_commerce.api.utils import api_response, require_customer
from lens_commerce.utils.india import normalize_mobile

CUSTOMER_ROLE = "Customer"
EMAIL_VERIFICATION_TTL_HOURS = 48
MAX_NAME_LENGTH = 140
GENERIC_LOGIN_ERROR = "Invalid login credentials"


# --------------------------------------------------------------------- helpers
def _settings():
	return frappe.get_cached_doc("Lens Commerce Settings")


def _storefront_url(path: str) -> str:
	base = (_settings().storefront_url or "http://localhost:3000").rstrip("/")
	return f"{base}{path}"


def _password_feedback(password: str, user_data: tuple = ()):
	result = test_password_strength(password, user_data=user_data) or {}
	feedback = result.get("feedback") or {}
	if feedback and not feedback.get("password_policy_validation_passed", False):
		suggestions = " ".join(feedback.get("suggestions") or [])
		frappe.throw(_("Password is too weak. {0}").format(suggestions).strip())


def serialize_profile(customer: str) -> dict:
	p = frappe.db.get_value(
		"Customer Profile",
		customer,
		[
			"name",
			"full_name",
			"email",
			"mobile",
			"email_verified",
			"marketing_consent",
			"default_shipping_address",
			"default_billing_address",
		],
		as_dict=True,
	)
	return {
		"id": p.name,
		"full_name": p.full_name,
		"email": p.email,
		"mobile": p.mobile,
		"email_verified": bool(p.email_verified),
		"marketing_consent": bool(p.marketing_consent),
		"default_shipping_address": p.default_shipping_address,
		"default_billing_address": p.default_billing_address,
	}


def resolve_login_user(identifier: str) -> str:
	"""Map an email or 10-digit mobile to a User name. Unknown identifiers are returned as-is
	so authentication fails with the generic message."""
	identifier = (identifier or "").strip()
	mobile = normalize_mobile(identifier)
	if mobile:
		user = frappe.db.get_value("Customer Profile", {"mobile": mobile}, "user")
		if user:
			return user
	return identifier.lower()


def assert_storefront_user(user: str):
	"""Only enabled Website Users with an unblocked Customer Profile may use storefront auth."""
	if frappe.get_cached_value("User", user, "user_type") != "Website User":
		raise frappe.AuthenticationError(_(GENERIC_LOGIN_ERROR))
	if CUSTOMER_ROLE not in frappe.get_roles(user):
		raise frappe.AuthenticationError(_(GENERIC_LOGIN_ERROR))
	profile = frappe.db.get_value("Customer Profile", {"user": user}, ["name", "is_blocked"], as_dict=True)
	if not profile:
		raise frappe.AuthenticationError(_(GENERIC_LOGIN_ERROR))
	if profile.is_blocked:
		raise frappe.AuthenticationError(_("This account is blocked. Please contact support."))
	return profile.name


def _send_email(recipients: list[str], subject: str, message: str, delayed: bool = True):
	"""Email failures (e.g. no outgoing account configured) must not break registration or
	password reset; they are logged for ops and the user can request a resend."""
	try:
		frappe.sendmail(recipients=recipients, subject=subject, message=message, delayed=delayed)
	except frappe.OutgoingEmailError:
		frappe.clear_last_message()
		frappe.log_error(title="Lens Commerce: customer email not sent", message=subject)


def send_verification_email(customer: str):
	token = frappe.generate_hash(length=32)
	frappe.db.set_value(
		"Customer Profile",
		customer,
		{"email_verification_hash": sha256_hash(token), "email_verification_sent_on": now_datetime()},
		update_modified=False,
	)
	email, name = frappe.db.get_value("Customer Profile", customer, ["email", "full_name"])
	link = _storefront_url(f"/verify-email?token={token}")
	_send_email(
		[email],
		_("Verify your email address"),
		_(
			"Hello {0},<br><br>Please confirm your email address by opening the link below. "
			"The link is valid for {1} hours.<br><br><a href='{2}'>{2}</a>"
		).format(frappe.utils.escape_html(name), EMAIL_VERIFICATION_TTL_HOURS, link),
	)
	return token


# ------------------------------------------------------------------- endpoints
@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def register(
	full_name: str,
	email: str,
	mobile: str,
	password: str,
	date_of_birth: str,
	privacy_consent: int,
	privacy_policy_version: str,
	marketing_consent: int = 0,
):
	full_name = (full_name or "").strip()
	if not full_name or len(full_name) > MAX_NAME_LENGTH:
		frappe.throw(_("Enter your full name"))

	email = (email or "").strip().lower()
	if not validate_email_address(email):
		frappe.throw(_("Enter a valid email address"))

	normalized_mobile = normalize_mobile(mobile)
	if not normalized_mobile:
		frappe.throw(_("Enter a valid 10-digit Indian mobile number"))

	if not frappe.utils.cint(privacy_consent):
		frappe.throw(_("You must accept the privacy policy to create an account"))
	current_version = _settings().privacy_policy_version
	if privacy_policy_version != current_version:
		frappe.throw(_("The privacy policy has been updated. Please review it and try again."))

	dob = getdate(date_of_birth)
	min_age = _settings().min_customer_age or 18
	if getdate(add_years(dob, min_age)) > getdate(today()):
		frappe.throw(_("You must be at least {0} years old to register").format(min_age))

	if frappe.db.exists("User", email):
		frappe.throw(_("An account with this email already exists"), frappe.DuplicateEntryError)
	if frappe.db.exists("Customer Profile", {"mobile": normalized_mobile}):
		frappe.throw(_("An account with this mobile number already exists"), frappe.DuplicateEntryError)

	_password_feedback(password, user_data=(full_name, email, normalized_mobile))

	first_name, _sep, last_name = full_name.partition(" ")
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": first_name,
			"last_name": last_name,
			"mobile_no": normalized_mobile,
			"send_welcome_email": 0,
			"new_password": password,
			"roles": [{"role": CUSTOMER_ROLE}],
		}
	)
	user.flags.ignore_password_policy = False
	user.insert(ignore_permissions=True)

	profile = frappe.get_doc(
		{
			"doctype": "Customer Profile",
			"user": user.name,
			"full_name": full_name,
			"mobile": normalized_mobile,
			"date_of_birth": dob,
			"privacy_consent_version": current_version,
			"privacy_consent_at": now_datetime(),
			"marketing_consent": frappe.utils.cint(marketing_consent),
		}
	).insert(ignore_permissions=True)

	send_verification_email(profile.name)
	return api_response({"customer": profile.name, "email_verification_required": True})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=15 * 60)
def login(usr: str, pwd: str):
	login_manager = frappe.local.login_manager
	login_manager.authenticate(user=resolve_login_user(usr), pwd=pwd)
	try:
		customer = assert_storefront_user(login_manager.user)
	except frappe.AuthenticationError as e:
		login_manager.fail(str(e) or GENERIC_LOGIN_ERROR, user=login_manager.user)
	login_manager.post_login()
	return api_response(
		{"profile": serialize_profile(customer), "csrf_token": frappe.sessions.get_csrf_token()}
	)


@frappe.whitelist(methods=["POST"])
def logout():
	frappe.local.login_manager.logout()
	return api_response({"logged_out": True})


@frappe.whitelist(methods=["GET"])
def me():
	from lens_commerce.services import cart as cart_service

	customer = require_customer()
	profile = serialize_profile(customer)
	profile["cart_count"] = cart_service.count(customer)
	return api_response(profile)


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=3, seconds=60 * 60)
def forgot_password(email: str):
	"""Always returns the same response so account existence is not revealed."""
	email = (email or "").strip().lower()
	user = frappe.db.get_value("User", {"name": email, "enabled": 1}, "name")
	if user:
		try:
			assert_storefront_user(user)
		except frappe.AuthenticationError:
			user = None
	if user:
		link = frappe.get_doc("User", user)._reset_password(send_email=False)
		key = parse_qs(urlparse(link).query).get("key", [""])[0]
		reset_link = _storefront_url(f"/reset-password?key={key}")
		_send_email(
			[email],
			_("Reset your password"),
			_(
				"Use the link below to set a new password. If you did not ask for this, ignore this email."
				"<br><br><a href='{0}'>{0}</a>"
			).format(reset_link),
			delayed=False,
		)
	return api_response({"message": _("If an account exists for this email, a reset link has been sent.")})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def reset_password(key: str, new_password: str):
	result = frappe_update_password(new_password=new_password, key=key, logout_all_sessions=1)
	if frappe.local.response.get("http_status_code") == 410:
		frappe.throw(_("This reset link is invalid or has expired"), frappe.AuthenticationError)
	return api_response({"password_updated": True, "redirect": result})


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=5, seconds=60 * 60)
def change_password(old_password: str, new_password: str):
	require_customer()
	frappe_update_password(new_password=new_password, old_password=old_password, logout_all_sessions=1)
	if frappe.local.response.get("http_status_code") == 410:
		frappe.throw(_("Current password is incorrect"), frappe.AuthenticationError)
	return api_response({"password_updated": True})


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=10, seconds=60 * 60)
def verify_email(token: str):
	if not token:
		frappe.throw(_("Invalid verification link"))
	profile = frappe.db.get_value(
		"Customer Profile",
		{"email_verification_hash": sha256_hash(token)},
		["name", "email_verification_sent_on"],
		as_dict=True,
	)
	if not profile or (
		time_diff_in_hours(now_datetime(), profile.email_verification_sent_on) > EMAIL_VERIFICATION_TTL_HOURS
	):
		frappe.throw(_("This verification link is invalid or has expired"))
	frappe.db.set_value(
		"Customer Profile",
		profile.name,
		{"email_verified": 1, "email_verified_on": now_datetime(), "email_verification_hash": None},
	)
	return api_response({"email_verified": True})


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=3, seconds=60 * 60)
def resend_verification():
	customer = require_customer()
	if frappe.db.get_value("Customer Profile", customer, "email_verified"):
		return api_response({"email_verified": True})
	send_verification_email(customer)
	return api_response({"sent": True})
