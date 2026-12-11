"""Prescription verification workflow and Rx <-> order matching (docs/06-workflows.md §6.2).

Verification states: Pending -> Under Review -> Approved / Rejected / Needs Info.
Prescription statuses follow: Submitted (Pending) -> Under Review -> Approved / Rejected;
Needs Info sends the prescription back to Draft so the customer can correct it.

`sync_order()` reconciles a Sales Order's Rx states (Prescription Pending / Under Review /
Approved -> Processing) from its prescriptions and verifications; every Rx-affecting action
calls it instead of transitioning orders directly.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, today

from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import order_state_machine as osm
from lens_commerce.services import rx_policy

REVIEWER_ROLES = ("Optometrist", "Lens Admin", "System Manager")
OPEN = ("Pending", "Under Review")
RX_ORDER_STATES = ("Pending", "Prescription Pending", "Prescription Under Review", "Prescription Approved")
EYE_FIELD = {"Right": ("od",), "Left": ("os",), "Both": ("od", "os")}
EYE_LABEL = {"od": "Right eye", "os": "Left eye"}
CHECKLIST = ("legible", "within_validity", "prescriber_details_present", "values_match_order")


# ---------------------------------------------------------------- matching


def _same(a, b) -> bool:
	return abs(flt(a) - flt(b)) < 0.001


def match_report(order: str, prescription: str | None = None) -> list[dict]:
	"""Compare the order's lens lines with their prescription.

	Returns one row per (line, eye, parameter) mismatch: {item, product, eye, param, ordered, rx,
	severity}. severity "error" (SPH/CYL/AXIS/ADD or eye missing) blocks automatic approval;
	"warning" (BC/DIA differ from the prescriber's stated fit) is informational.
	When `prescription` is given only lines using that prescription are checked.
	"""
	from lens_commerce.services import cart as cart_service

	so = frappe.get_doc("Sales Order", order)
	lines = [
		r
		for r in so.items
		if r.eye in EYE_FIELD
		and frappe.get_cached_value("Product", r.product, "product_type") == "Contact Lens"
		and (prescription is None or (r.prescription or so.prescription) == prescription)
	]
	if not lines:
		return []
	details = cart_service._variant_details([r.product_variant for r in lines])
	rx_cache: dict[str, dict | None] = {}
	issues = []
	for row in lines:
		rx_name = row.prescription or so.prescription
		if rx_name not in rx_cache:
			rx_cache[rx_name] = (
				frappe.db.get_value("Prescription", rx_name, "*", as_dict=True) if rx_name else None
			)
		rx = rx_cache[rx_name]
		d = details.get(row.product_variant) or frappe._dict()
		product = d.product_name or row.product

		def issue(eye, param, ordered, rx_value, severity="error", row=row, product=product):
			issues.append(
				{
					"item": row.name,
					"product": product,
					"eye": EYE_LABEL[eye],
					"param": param,
					"ordered": ordered,
					"rx": rx_value,
					"severity": severity,
				}
			)

		for eye in EYE_FIELD[row.eye]:
			if not rx:
				issue(eye, "Prescription", None, None)
				continue
			v = {p: rx.get(f"{eye}_{p}") for p in ("sph", "cyl", "axis", "add", "bc", "dia")}
			if v["sph"] is None and not flt(v["cyl"]):
				issue(eye, "Prescription", None, None)
				continue
			if not _same(d.sph, v["sph"]):
				issue(eye, "SPH", d.sph, v["sph"])
			if not _same(d.cyl, v["cyl"]):
				issue(eye, "CYL", d.cyl, v["cyl"])
			elif flt(d.cyl) and cint(d.axis) != cint(v["axis"]):
				issue(eye, "AXIS", cint(d.axis) or None, cint(v["axis"]) or None)
			if flt(d.get("add")) and not _same(d.get("add"), v["add"]):
				issue(eye, "ADD", d.get("add"), v["add"])
			if flt(v["bc"]) and flt(d.base_curve) and not _same(d.base_curve, v["bc"]):
				issue(eye, "BC", flt(d.base_curve), flt(v["bc"]), "warning")
			if flt(v["dia"]) and flt(d.diameter) and not _same(d.diameter, v["dia"]):
				issue(eye, "DIA", flt(d.diameter), flt(v["dia"]), "warning")
	return issues


def has_errors(issues: list[dict]) -> bool:
	return any(i["severity"] == "error" for i in issues)


# ---------------------------------------------------------------- verifications


def _latest(prescription: str, order: str | None):
	rows = frappe.get_all(
		"Prescription Verification",
		filters={"prescription": prescription, "sales_order": order or ("is", "not set")},
		fields=["name", "status"],
		order_by="creation desc",
		limit=1,
	)
	return rows[0] if rows else None


def _set_rx_status(prescription: str, status: str, **values):
	frappe.db.set_value("Prescription", prescription, {"status": status, **values}, update_modified=True)


def request(prescription: str, order: str | None = None) -> str | None:
	"""Make sure `prescription` (for `order`, if given) is in the optometrist queue.

	Draft prescriptions become Submitted. An order needs no verification when the
	prescription is already approved and matches every line. Returns the verification name.
	"""
	rx = frappe.db.get_value("Prescription", prescription, ["status", "customer"], as_dict=True)
	if rx.status in ("Rejected", "Expired"):
		frappe.throw(_("This prescription is {0}. Please upload a new one.").format(_(rx.status).lower()))
	if rx.status == "Draft":
		_set_rx_status(prescription, "Submitted", rejection_reason=None)
		rx.status = "Submitted"
	if order and rx.status == "Approved" and rx_policy.is_usable(prescription, rx.customer):
		if not has_errors(match_report(order, prescription)):
			return None

	latest = _latest(prescription, order)
	if latest and latest.status in OPEN:
		return latest.name
	if order:
		standalone = _latest(prescription, None)
		if standalone and standalone.status in OPEN:
			# adopt the open review so the optometrist checks the order lines in the same pass
			frappe.db.set_value("Prescription Verification", standalone.name, "sales_order", order)
			return standalone.name
	elif rx.status == "Approved":
		return None
	doc = frappe.get_doc(
		{
			"doctype": "Prescription Verification",
			"prescription": prescription,
			"sales_order": order,
			"status": "Pending",
		}
	)
	doc.insert(ignore_permissions=True)
	return doc.name


def _get_open(verification: str):
	doc = frappe.get_doc("Prescription Verification", verification, for_update=True)
	if doc.status not in OPEN:
		frappe.throw(_("This verification is already {0}").format(_(doc.status)), InvalidTransitionError)
	return doc


def start_review(verification: str) -> dict:
	frappe.only_for(REVIEWER_ROLES)
	doc = _get_open(verification)
	if doc.status == "Under Review":
		return {"status": doc.status}
	doc.status = "Under Review"
	doc.verifier = frappe.session.user
	doc.save(ignore_permissions=True)
	if frappe.db.get_value("Prescription", doc.prescription, "status") == "Submitted":
		_set_rx_status(doc.prescription, "Under Review")
	return {"status": doc.status}


def decide(verification: str, decision: str, notes: str | None = None, checklist: dict | None = None) -> dict:
	"""Optometrist decision: Approved, Rejected or Needs Info."""
	frappe.only_for(REVIEWER_ROLES)
	if decision not in ("Approved", "Rejected", "Needs Info"):
		frappe.throw(_("Unknown decision {0}").format(decision))
	doc = _get_open(verification)
	rx = frappe.get_doc("Prescription", doc.prescription)
	for field in CHECKLIST:
		if checklist and field in checklist:
			doc.set(field, cint(checklist[field]))
	if notes is not None:
		doc.notes = (notes or "").strip() or None

	if decision == "Approved":
		if rx.prescription_type == "Spectacle":
			frappe.throw(_("Spectacle prescriptions cannot be approved for contact lenses. Use Needs Info."))
		if getdate(rx.expiry_date) < getdate(today()):
			frappe.throw(_("This prescription has expired"))
		if doc.sales_order and has_errors(match_report(doc.sales_order, rx.name)) and not doc.notes:
			frappe.throw(_("The order does not match the prescription. Add notes explaining the approval."))

	doc.status = decision
	doc.save(ignore_permissions=True)

	if decision == "Approved":
		if rx.status != "Approved":
			_set_rx_status(
				rx.name,
				"Approved",
				verified_by=frappe.session.user,
				verified_on=now_datetime(),
				rejection_reason=None,
			)
		_auto_approve_matching(rx.name, exclude=doc.name)
	elif rx.status != "Approved":
		# an approved Rx stays approved when only the order match failed
		_set_rx_status(rx.name, "Rejected" if decision == "Rejected" else "Draft", rejection_reason=doc.notes)

	for order in _orders_for(rx.name, doc.sales_order):
		sync_order(order, source="Admin", reason=f"Prescription {decision.lower()}")
	return {"status": doc.status}


def _auto_approve_matching(prescription: str, exclude: str):
	"""Close other open order verifications for a just-approved Rx whose order lines match."""
	for v in frappe.get_all(
		"Prescription Verification",
		filters={"prescription": prescription, "status": ("in", OPEN), "name": ("!=", exclude)},
		fields=["name", "sales_order"],
	):
		if v.sales_order and has_errors(match_report(v.sales_order, prescription)):
			continue
		doc = frappe.get_doc("Prescription Verification", v.name)
		doc.update({f: 1 for f in CHECKLIST})
		doc.status = "Approved"
		doc.notes = doc.notes or _("Prescription approved; values match the order")
		doc.save(ignore_permissions=True)


def _orders_for(prescription: str, extra: str | None = None) -> list[str]:
	orders = set(
		frappe.get_all(
			"Sales Order",
			filters={"prescription": prescription, "docstatus": 1, "status": ("in", RX_ORDER_STATES)},
			pluck="name",
		)
	)
	orders.update(
		frappe.get_all(
			"Sales Order Item",
			filters={"prescription": prescription, "parenttype": "Sales Order", "docstatus": 1},
			pluck="parent",
		)
	)
	if extra:
		orders.add(extra)
	return sorted(o for o in orders if frappe.db.get_value("Sales Order", o, "status") in RX_ORDER_STATES)


# ---------------------------------------------------------------- order reconciliation


def order_rx_state(order: str) -> str:
	"""'satisfied' | 'review' (verification open) | 'pending' (customer must act)."""
	so = frappe.get_doc("Sales Order", order)
	if not so.prescription_required:
		return "satisfied"
	names = set()
	for row in so.items:
		if rx_policy.product_requires_rx(row.product):
			rx = row.prescription or so.prescription
			if not rx:
				return "pending"
			names.add(rx)
	if not names:
		return "satisfied"

	states = []
	for rx in names:
		usable = rx_policy.is_usable(rx, so.customer)
		latest = _latest(rx, order)
		if latest:
			if latest.status == "Approved" and usable:
				states.append("satisfied")
			elif latest.status in OPEN:
				states.append("review")
			else:
				states.append("pending")
		elif usable and not has_errors(match_report(order, rx)):
			states.append("satisfied")
		elif frappe.db.get_value("Prescription", rx, "status") in ("Submitted", "Under Review"):
			states.append("review")
		else:
			states.append("pending")
	if "pending" in states:
		return "pending"
	return "review" if "review" in states else "satisfied"


def _payment_ok(order: str) -> bool:
	method, status = frappe.db.get_value("Sales Order", order, ["payment_method", "payment_status"])
	return method == "COD" or status == "Paid"


# status -> path of transitions towards each target
_PATHS = {
	"pending": {
		"Pending": ("Prescription Pending",),
		"Prescription Under Review": ("Prescription Pending",),
	},
	"review": {
		"Pending": ("Prescription Pending", "Prescription Under Review"),
		"Prescription Pending": ("Prescription Under Review",),
	},
	"satisfied": {
		"Pending": ("Processing",),
		"Prescription Pending": ("Prescription Under Review", "Prescription Approved", "Processing"),
		"Prescription Under Review": ("Prescription Approved", "Processing"),
		"Prescription Approved": ("Processing",),
	},
}


def sync_order(order: str, source: str = "System", reason: str | None = None) -> str:
	"""Move an order through the Rx states to match its prescriptions. Returns the new status."""
	status = frappe.db.get_value("Sales Order", order, "status", for_update=True)
	if status not in RX_ORDER_STATES:
		return status
	state = order_rx_state(order)
	for step in _PATHS[state].get(status, ()):
		if step == "Processing" and not _payment_ok(order):
			break
		osm.transition(order, step, source=source, reason=reason or _reason(step))
		status = step
	return status


def _reason(step: str) -> str:
	return {
		"Prescription Pending": "Prescription required",
		"Prescription Under Review": "Prescription submitted for verification",
		"Prescription Approved": "Prescription verified",
		"Processing": "Order confirmed",
	}.get(step, step)


def detach_order(order: str):
	"""Cancelled order: keep open reviews of its prescriptions, but no longer tied to the order."""
	for name in frappe.get_all(
		"Prescription Verification",
		filters={"sales_order": order, "status": ("in", OPEN)},
		pluck="name",
	):
		frappe.db.set_value("Prescription Verification", name, "sales_order", None)


# ---------------------------------------------------------------- scheduler


def expire_prescriptions():
	"""Daily: approved prescriptions past their expiry date become Expired."""
	for name in frappe.get_all(
		"Prescription",
		filters={"status": "Approved", "expiry_date": ("<", today())},
		pluck="name",
	):
		_set_rx_status(name, "Expired")
