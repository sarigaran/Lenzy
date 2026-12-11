"""Typed errors. Frappe maps `http_status_code` onto the HTTP response."""

import frappe


class LensCommerceError(frappe.ValidationError):
	http_status_code = 422


class OutOfStockError(LensCommerceError):
	http_status_code = 409


class InvalidTransitionError(LensCommerceError):
	http_status_code = 409


class PrescriptionRequiredError(LensCommerceError):
	http_status_code = 422


class NotCustomerError(frappe.PermissionError):
	http_status_code = 403


class CouponError(LensCommerceError):
	http_status_code = 422


class EmptyCartError(LensCommerceError):
	http_status_code = 422
