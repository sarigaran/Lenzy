"""Phase 7: prescription upload/management, private files, verification workflow, Rx <-> order matching."""

import frappe
from frappe.utils import add_days, add_months, getdate, today

from lens_commerce.api.v1 import admin as admin_api
from lens_commerce.exceptions import InvalidTransitionError
from lens_commerce.services import order_state_machine as osm
from lens_commerce.services import prescriptions, rx_files, rx_verification
from lens_commerce.tests import factories as f
from lens_commerce.tests.test_phase3_auth_permissions import make_staff
from lens_commerce.tests.test_phase4_catalog import variant_for
from lens_commerce.tests.test_phase6_checkout import Phase6Case, as_customer, stock


def _pdf(js: bool = False) -> bytes:
	from io import BytesIO

	from pypdf import PdfWriter

	writer = PdfWriter()
	writer.add_blank_page(width=200, height=200)
	if js:
		writer.add_js("app.alert('x');")
	buf = BytesIO()
	writer.write(buf)
	return buf.getvalue()


PDF = _pdf()
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
RX_VALUES = {
	"patient_name": "Asha Kumar",
	"prescription_date": add_days(today(), -20),
	"prescriber_name": "Dr. Rao",
	"od_sph": "-2.00",
	"os_sph": "-2.00",
}
CHECKLIST = {
	"legible": 1,
	"within_validity": 1,
	"prescriber_details_present": 1,
	"values_match_order": 1,
}


class Phase7Case(Phase6Case):
	def setUp(self):
		super().setUp()
		self.batch = stock(self.variant, 10)
		self.address = f.make_address(self.customer).name
		self.optometrist = make_staff("Optometrist")

	def new_rx(self, customer=None, submit=False, upload=("rx.pdf", PDF), **values):
		return prescriptions.create(
			customer or self.customer, {**RX_VALUES, **values}, submit=submit, upload=upload
		)

	def order(self, prescription=None, sph=-2.0):
		from lens_commerce.services import checkout

		self.add_pair(sph=sph)
		order, _ = checkout.place_order(
			self.customer,
			shipping_address=self.address,
			payment_method="COD",
			idempotency_key=frappe.generate_hash(length=16),
			prescription=prescription,
		)
		return order

	def status(self, order):
		return frappe.db.get_value("Sales Order", order, "status")

	def verification(self, rx, order=None):
		return frappe.get_all(
			"Prescription Verification",
			filters={"prescription": rx, **({"sales_order": order} if order else {})},
			fields=["name", "status", "sales_order"],
			order_by="creation desc",
		)

	def review(self, verification, decision="Approved", notes=None, checklist=None):
		frappe.set_user(self.optometrist)
		try:
			rx_verification.start_review(verification)
			return rx_verification.decide(verification, decision, notes, checklist or CHECKLIST)
		finally:
			frappe.set_user("Administrator")


# ---------------------------------------------------------------------- files
class TestRxFiles(Phase7Case):
	def test_magic_bytes_must_match_extension(self):
		self.assertEqual(rx_files.validate("scan.PNG", PNG), "png")
		self.assertEqual(rx_files.validate("scan.jpeg", b"\xff\xd8\xff\xe0" + b"0" * 10), "jpg")
		for name, content in (
			("rx.pdf", b"<html><script>alert(1)</script>"),  # HTML renamed to .pdf
			("rx.png", PDF),  # mismatched type
			("rx.exe", b"MZ\x90\x00"),
			("rx.svg", b"<svg/>"),
			("rx.pdf", b""),
			("rx.pdf", b"%PDF-1.4\ntruncated"),  # unreadable
			("rx.pdf", _pdf(js=True)),  # embedded JavaScript
		):
			with self.assertRaises(rx_files.InvalidFileError, msg=name):
				rx_files.validate(name, content)

	def test_size_limit(self):
		with self.assertRaises(rx_files.InvalidFileError):
			rx_files.validate("big.pdf", PDF + b"0" * rx_files.MAX_BYTES)

	def test_file_is_private_and_randomly_named(self):
		rx = self.new_rx()
		url = frappe.db.get_value("Prescription", rx["id"], "prescription_file")
		self.assertTrue(url.startswith("/private/files/rx-"))
		self.assertNotIn("rx.pdf", url)
		file = frappe.get_doc("File", {"file_url": url})
		self.assertEqual((file.is_private, file.attached_to_name), (1, rx["id"]))
		self.assertTrue(rx["has_file"])
		self.assertEqual(rx["file_type"], "pdf")

	def test_bad_file_writes_nothing(self):
		before = frappe.db.count("Prescription", {"customer": self.customer})
		with self.assertRaises(rx_files.InvalidFileError):
			self.new_rx(upload=("rx.pdf", b"not a pdf"))
		self.assertEqual(frappe.db.count("Prescription", {"customer": self.customer}), before)


# ---------------------------------------------------------------------- customer management
class TestCustomerPrescriptions(Phase7Case):
	def test_create_list_update_delete(self):
		rx = self.new_rx(upload=None)
		self.assertEqual((rx["status"], rx["od"]["sph"], rx["can_edit"]), ("Draft", -2.0, True))
		months = frappe.db.get_single_value("Lens Commerce Settings", "rx_validity_months") or 12
		self.assertEqual(getdate(rx["expiry_date"]), getdate(add_months(add_days(today(), -20), months)))
		self.assertEqual([r["id"] for r in prescriptions.list_for(self.customer)], [rx["id"]])

		rx = prescriptions.update(
			self.customer, rx["id"], {"od_cyl": "-0.75", "od_axis": "90"}, upload=("new.png", PNG)
		)
		self.assertEqual((rx["od"]["cyl"], rx["od"]["axis"], rx["file_type"]), (-0.75, 90, "png"))
		# old file replaced, only one file attached
		self.assertEqual(frappe.db.count("File", {"attached_to_name": rx["id"]}), 1)

		prescriptions.delete(self.customer, rx["id"])
		self.assertFalse(frappe.db.exists("Prescription", rx["id"]))
		self.assertEqual(frappe.db.count("File", {"attached_to_name": rx["id"]}), 0)

	def test_validation(self):
		with self.assertRaises(frappe.ValidationError):
			self.new_rx(upload=None, od_sph="-2.10")  # not a 0.25 step
		with self.assertRaises(frappe.ValidationError):
			self.new_rx(upload=None, od_cyl="-1.25")  # CYL without axis
		with self.assertRaises(frappe.ValidationError):
			self.new_rx(upload=None, prescription_date=add_days(today(), 1))
		with self.assertRaises(frappe.ValidationError):
			self.new_rx(upload=None, od_sph=None, os_sph=None)  # no values and no file
		# file alone is enough (customer did not type the values)
		self.assertEqual(self.new_rx(od_sph=None, os_sph=None)["status"], "Draft")

	def test_other_customers_cannot_see_or_change(self):
		rx = self.new_rx()
		other = f.make_customer().name
		for call in (
			lambda: prescriptions.get(rx["id"], other),
			lambda: prescriptions.update(other, rx["id"], {"patient_name": "X"}),
			lambda: prescriptions.submit(other, rx["id"]),
			lambda: prescriptions.delete(other, rx["id"]),
		):
			with self.assertRaises(frappe.DoesNotExistError):
				call()
		self.assertEqual(prescriptions.list_for(other), [])

	def test_submitted_rx_is_locked(self):
		rx = self.new_rx(submit=True)
		self.assertEqual(rx["status"], "Submitted")
		self.assertFalse(rx["can_edit"])
		with self.assertRaises(InvalidTransitionError):
			prescriptions.update(self.customer, rx["id"], {"od_sph": "-3.00"})
		with self.assertRaises(InvalidTransitionError):
			prescriptions.submit(self.customer, rx["id"])
		self.assertEqual(len(self.verification(rx["id"])), 1)


# ---------------------------------------------------------------------- privacy
class TestRxPrivacy(Phase7Case):
	def test_support_agent_denied(self):
		rx = self.new_rx()
		agent = make_staff("Support Agent")
		self.assertFalse(frappe.has_permission("Prescription", "read", rx["id"], user=agent))
		self.assertFalse(frappe.has_permission("Prescription Verification", "read", user=agent))
		frappe.set_user(agent)
		try:
			with self.assertRaises(frappe.DoesNotExistError):
				prescriptions.check_download(rx["id"])
			with self.assertRaises(frappe.PermissionError):
				admin_api.rx_match_report("RXV-00001")
		finally:
			frappe.set_user("Administrator")
		denied = frappe.get_all(
			"Audit Log",
			filters={"action": "Permission Denied", "reference_name": rx["id"], "user": agent},
		)
		self.assertEqual(len(denied), 1)

	def test_download_owner_and_optometrist_audited(self):
		rx = self.new_rx()
		as_customer(self.customer)
		try:
			prescriptions.check_download(rx["id"])
			rx_files.stream(rx["id"])
			self.assertEqual(frappe.local.response.filecontent, PDF)
			self.assertEqual(frappe.local.response.display_content_as, "inline")
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(self.optometrist)
		try:
			prescriptions.check_download(rx["id"])
		finally:
			frappe.set_user("Administrator")
		other = f.make_customer().name
		as_customer(other)
		try:
			with self.assertRaises(frappe.DoesNotExistError):
				prescriptions.check_download(rx["id"])
		finally:
			frappe.set_user("Administrator")
		self.assertTrue(
			frappe.db.exists("Audit Log", {"action": "Download File", "reference_name": rx["id"]})
		)

	def test_optometrist_sees_only_rx_orders(self):
		rx_order = self.order()
		set_mode = frappe.db.set_single_value
		set_mode("Lens Commerce Settings", "rx_required_mode", "Optional")
		frappe.clear_document_cache("Lens Commerce Settings", "Lens Commerce Settings")
		plain_order = self.order()
		self.assertTrue(frappe.has_permission("Sales Order", "read", rx_order, user=self.optometrist))
		self.assertFalse(frappe.has_permission("Sales Order", "read", plain_order, user=self.optometrist))
		frappe.set_user(self.optometrist)
		try:
			visible = frappe.get_list(
				"Sales Order", filters={"name": ("in", (rx_order, plain_order))}, pluck="name"
			)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(visible, [rx_order])


# ---------------------------------------------------------------------- workflow
class TestVerificationWorkflow(Phase7Case):
	def test_order_without_rx_then_attach_and_approve(self):
		order = self.order()
		self.assertEqual(self.status(order), "Prescription Pending")

		rx = self.new_rx()
		self.assertEqual(
			prescriptions.attach_to_order(self.customer, order, rx["id"]), "Prescription Under Review"
		)
		self.assertEqual(frappe.db.get_value("Prescription", rx["id"], "status"), "Submitted")
		[v] = self.verification(rx["id"], order)
		self.assertEqual(v.status, "Pending")

		frappe.set_user(self.optometrist)
		try:
			rx_verification.start_review(v.name)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("Prescription", rx["id"], "status"), "Under Review")
		self.review(v.name)

		self.assertEqual(self.status(order), "Processing")
		rx_doc = frappe.get_doc("Prescription", rx["id"])
		self.assertEqual((rx_doc.status, rx_doc.verified_by), ("Approved", self.optometrist))
		history = frappe.get_all(
			"Order Status History", filters={"sales_order": order}, order_by="creation asc", pluck="to_status"
		)
		self.assertEqual(
			history,
			[
				"Prescription Pending",
				"Prescription Under Review",
				"Prescription Approved",
				"Processing",
			],
		)

	def test_place_order_with_submitted_rx_goes_to_review(self):
		rx = self.new_rx(submit=True)
		order = self.order(prescription=rx["id"])
		self.assertEqual(self.status(order), "Prescription Under Review")
		# the open standalone review was adopted for the order, not duplicated
		[v] = self.verification(rx["id"])
		self.assertEqual(v.sales_order, order)

	def test_needs_info_and_resubmit(self):
		rx = self.new_rx(submit=True)
		order = self.order(prescription=rx["id"])
		[v] = self.verification(rx["id"], order)
		with self.assertRaises(frappe.ValidationError):  # notes required
			self.review(v.name, "Needs Info", notes="")
		self.review(v.name, "Needs Info", notes="Prescriber registration number is missing")
		self.assertEqual(self.status(order), "Prescription Pending")
		got = prescriptions.get(rx["id"], self.customer)
		self.assertEqual((got["status"], got["needs_info"], got["can_edit"]), ("Draft", True, True))
		self.assertIn("registration", got["review_note"])

		prescriptions.update(self.customer, rx["id"], {"prescriber_registration_no": "TNMC 12345"})
		prescriptions.submit(self.customer, rx["id"], order=order)
		self.assertEqual(self.status(order), "Prescription Under Review")
		self.assertEqual(len(self.verification(rx["id"], order)), 2)

	def test_reject(self):
		rx = self.new_rx(submit=True)
		order = self.order(prescription=rx["id"])
		[v] = self.verification(rx["id"], order)
		self.review(v.name, "Rejected", notes="Prescription is older than one year")
		self.assertEqual(self.status(order), "Prescription Pending")
		got = prescriptions.get(rx["id"], self.customer)
		self.assertEqual(got["status"], "Rejected")
		# a rejected prescription cannot be attached again
		with self.assertRaises(frappe.ValidationError):
			prescriptions.attach_to_order(self.customer, order, rx["id"])
		with self.assertRaises(InvalidTransitionError):
			self.review(v.name)  # already decided

	def test_checklist_required_and_only_reviewers_decide(self):
		rx = self.new_rx(submit=True)
		[v] = self.verification(rx["id"])
		with self.assertRaises(frappe.ValidationError):
			self.review(v.name, checklist={"legible": 1})
		as_customer(self.customer)
		try:
			with self.assertRaises(frappe.PermissionError):
				rx_verification.decide(v.name, "Approved", checklist=CHECKLIST)
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(make_staff("Order Manager"))
		try:
			with self.assertRaises(frappe.PermissionError):
				rx_verification.start_review(v.name)
		finally:
			frappe.set_user("Administrator")

	def test_spectacle_rx_cannot_be_approved(self):
		rx = self.new_rx(submit=True, prescription_type="Spectacle")
		[v] = self.verification(rx["id"])
		with self.assertRaises(frappe.ValidationError):
			self.review(v.name)

	def test_standalone_approval_advances_waiting_orders(self):
		rx = self.new_rx(submit=True)
		[standalone] = self.verification(rx["id"])
		self.review(standalone.name)  # no order: rx approved on its own
		self.assertEqual(frappe.db.get_value("Prescription", rx["id"], "status"), "Approved")
		# approved and matching -> order goes straight to Processing, no new verification
		order = self.order(prescription=rx["id"])
		self.assertEqual(self.status(order), "Processing")
		self.assertEqual(self.verification(rx["id"], order), [])

	def test_cancel_detaches_open_verification(self):
		rx = self.new_rx(submit=True)
		order = self.order(prescription=rx["id"])
		osm.transition(order, "Cancelled", source="Customer", reason="Changed my mind")
		[v] = self.verification(rx["id"])
		self.assertEqual((v.status, v.sales_order), ("Pending", None))

	def test_expiry_job(self):
		rx = self.new_rx(submit=True)
		[v] = self.verification(rx["id"])
		self.review(v.name)
		frappe.db.set_value("Prescription", rx["id"], "expiry_date", add_days(today(), -1))
		rx_verification.expire_prescriptions()
		self.assertEqual(frappe.db.get_value("Prescription", rx["id"], "status"), "Expired")
		with self.assertRaises(frappe.ValidationError):
			prescriptions.attach_to_order(self.customer, self.order(), rx["id"])


# ---------------------------------------------------------------------- matching
class TestRxOrderMatching(Phase7Case):
	def test_matching_lines_have_no_issues(self):
		rx = self.new_rx(od_bc="8.6", os_dia="14.2")
		order = self.order(prescription=rx["id"])
		self.assertEqual(rx_verification.match_report(order, rx["id"]), [])

	def test_mismatch_reported_and_blocks_silent_approval(self):
		rx = self.new_rx(od_sph="-2.50", od_bc="8.4", submit=True)
		order = self.order(prescription=rx["id"])
		issues = rx_verification.match_report(order, rx["id"])
		self.assertEqual(
			{(i["eye"], i["param"], i["severity"]) for i in issues},
			{("Right eye", "SPH", "error"), ("Right eye", "BC", "warning")},
		)
		sph = next(i for i in issues if i["param"] == "SPH")
		self.assertEqual((sph["ordered"], sph["rx"]), (-2.0, -2.5))

		[v] = self.verification(rx["id"], order)
		with self.assertRaises(frappe.ValidationError):  # mismatch needs an explanation
			self.review(v.name)
		frappe.db.set_value("Prescription Verification", v.name, "status", "Under Review")
		frappe.set_user(self.optometrist)
		try:
			rx_verification.decide(v.name, "Approved", "Confirmed with prescriber by phone", CHECKLIST)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(self.status(order), "Processing")

	def test_approved_rx_with_mismatch_needs_review(self):
		rx = self.new_rx(submit=True)
		[v] = self.verification(rx["id"])
		self.review(v.name)
		stock(variant_for(self.product.name, -1.0), 10)
		order = self.order(prescription=rx["id"], sph=-1.0)  # ordered power differs
		self.assertEqual(self.status(order), "Prescription Under Review")
		[ov] = self.verification(rx["id"], order)
		self.review(ov.name, "Rejected", notes="Ordered power does not match your prescription")
		# Rx itself stays approved; only this order waits for a matching prescription
		self.assertEqual(frappe.db.get_value("Prescription", rx["id"], "status"), "Approved")
		self.assertEqual(self.status(order), "Prescription Pending")

	def test_toric_axis_and_missing_eye(self):
		rx = self.new_rx(od_sph="-2.00", os_sph=None, od_cyl="-0.75", od_axis="180")
		order = self.order(prescription=rx["id"])
		issues = {(i["eye"], i["param"]) for i in rx_verification.match_report(order, rx["id"])}
		# ordered spherical lens for a toric right eye; left eye has SPH 0 on the Rx
		self.assertIn(("Right eye", "CYL"), issues)
		self.assertIn(("Left eye", "SPH"), issues)
