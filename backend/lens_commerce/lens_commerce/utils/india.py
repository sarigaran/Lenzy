"""India-specific validators shared across DocTypes and APIs."""

import re

# GST state codes (first two digits of a GSTIN).
GST_STATE_CODES: dict[str, str] = {
	"Jammu and Kashmir": "01",
	"Himachal Pradesh": "02",
	"Punjab": "03",
	"Chandigarh": "04",
	"Uttarakhand": "05",
	"Haryana": "06",
	"Delhi": "07",
	"Rajasthan": "08",
	"Uttar Pradesh": "09",
	"Bihar": "10",
	"Sikkim": "11",
	"Arunachal Pradesh": "12",
	"Nagaland": "13",
	"Manipur": "14",
	"Mizoram": "15",
	"Tripura": "16",
	"Meghalaya": "17",
	"Assam": "18",
	"West Bengal": "19",
	"Jharkhand": "20",
	"Odisha": "21",
	"Chhattisgarh": "22",
	"Madhya Pradesh": "23",
	"Gujarat": "24",
	"Dadra and Nagar Haveli and Daman and Diu": "26",
	"Maharashtra": "27",
	"Karnataka": "29",
	"Goa": "30",
	"Lakshadweep": "31",
	"Kerala": "32",
	"Tamil Nadu": "33",
	"Puducherry": "34",
	"Andaman and Nicobar Islands": "35",
	"Telangana": "36",
	"Andhra Pradesh": "37",
	"Ladakh": "38",
}

INDIAN_STATES: tuple[str, ...] = tuple(sorted(GST_STATE_CODES))

_GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
_PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")
_MOBILE_RE = re.compile(r"^[6-9][0-9]{9}$")
_GSTIN_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def is_valid_gstin(gstin: str | None) -> bool:
	"""Format + checksum check (GSTN mod-36 algorithm)."""
	if not gstin:
		return False
	gstin = gstin.strip().upper()
	if not _GSTIN_RE.match(gstin):
		return False
	total = 0
	for i, ch in enumerate(gstin[:14]):
		product = _GSTIN_CHARSET.index(ch) * (2 if i % 2 else 1)
		total += product // 36 + product % 36
	check = _GSTIN_CHARSET[(36 - total % 36) % 36]
	return gstin[14] == check


def gstin_matches_state(gstin: str, state: str) -> bool:
	return GST_STATE_CODES.get(state) == gstin.strip()[:2]


def is_valid_pan(pan: str | None) -> bool:
	return bool(pan) and bool(_PAN_RE.match(pan.strip().upper()))


def is_valid_pincode(pincode: str | None) -> bool:
	return bool(pincode) and bool(_PINCODE_RE.match(str(pincode).strip()))


def normalize_mobile(mobile: str | None) -> str | None:
	"""Return 10-digit Indian mobile or None. Accepts +91 / 0 prefixes and spaces."""
	if not mobile:
		return None
	digits = re.sub(r"\D", "", mobile)
	if len(digits) == 12 and digits.startswith("91"):
		digits = digits[2:]
	elif len(digits) == 11 and digits.startswith("0"):
		digits = digits[1:]
	return digits if _MOBILE_RE.match(digits) else None
