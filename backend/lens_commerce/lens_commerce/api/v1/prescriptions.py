"""Customer prescriptions. create/update accept multipart form data with an optional `file`."""

import frappe
from frappe.rate_limiter import rate_limit
from frappe.utils import cint

from lens_commerce.api.utils import api_response, require_customer
from lens_commerce.services import prescriptions, rx_files


def _values(kwargs: dict) -> dict:
	values = dict(kwargs)
	for key in ("cmd", "name", "prescription", "submit", "order", "file"):
		values.pop(key, None)
	return values


@frappe.whitelist(methods=["GET"])
def list():
	customer = require_customer()
	return api_response(prescriptions.list_for(customer))


@frappe.whitelist(methods=["GET"])
def get(prescription: str):
	customer = require_customer()
	return api_response(prescriptions.get(prescription, customer))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=10, seconds=24 * 60 * 60)
def create(submit: int | str | None = None, order: str | None = None, **kwargs):
	customer = require_customer()
	rx = prescriptions.create(customer, _values(kwargs), submit=bool(cint(submit)) and not order)
	if order:
		prescriptions.attach_to_order(customer, order, rx["id"])
		rx = prescriptions.get(rx["id"], customer)
	return api_response(rx)


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def update(prescription: str, **kwargs):
	customer = require_customer()
	return api_response(prescriptions.update(customer, prescription, _values(kwargs)))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def submit(prescription: str, order: str | None = None):
	customer = require_customer()
	return api_response(prescriptions.submit(customer, prescription, order))


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60 * 60)
def delete(prescription: str):
	customer = require_customer()
	prescriptions.delete(customer, prescription)
	return api_response({"deleted": True})


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=60, seconds=60 * 60)
def download(prescription: str):
	"""Streams the private file to its owner or to staff with Prescription read access (audited)."""
	prescriptions.check_download(prescription)
	rx_files.stream(prescription)
