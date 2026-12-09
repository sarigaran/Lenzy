import unittest

from lens_commerce.utils.india import (
	GST_STATE_CODES,
	gstin_matches_state,
	is_valid_gstin,
	is_valid_pan,
	is_valid_pincode,
	normalize_mobile,
)


class TestIndiaUtils(unittest.TestCase):
	def test_gstin_checksum(self):
		self.assertTrue(is_valid_gstin("27AAPFU0939F1ZV"))
		self.assertTrue(is_valid_gstin(" 27aapfu0939f1zv "))
		self.assertFalse(is_valid_gstin("27AAPFU0939F1ZA"))  # bad checksum
		self.assertFalse(is_valid_gstin("27AAPFU0939F1Z"))  # short
		self.assertFalse(is_valid_gstin(None))

	def test_gstin_state(self):
		self.assertTrue(gstin_matches_state("27AAPFU0939F1ZV", "Maharashtra"))
		self.assertFalse(gstin_matches_state("27AAPFU0939F1ZV", "Karnataka"))

	def test_state_codes_cover_all_states_and_uts(self):
		self.assertEqual(len(GST_STATE_CODES), 36)
		self.assertEqual(len(set(GST_STATE_CODES.values())), 36)

	def test_pan(self):
		self.assertTrue(is_valid_pan("AAPFU0939F"))
		self.assertFalse(is_valid_pan("AAPFU0939"))

	def test_pincode(self):
		self.assertTrue(is_valid_pincode("600001"))
		self.assertFalse(is_valid_pincode("060001"))
		self.assertFalse(is_valid_pincode("60001"))

	def test_mobile(self):
		self.assertEqual(normalize_mobile("+91 98765 43210"), "9876543210")
		self.assertEqual(normalize_mobile("09876543210"), "9876543210")
		self.assertIsNone(normalize_mobile("5876543210"))
		self.assertIsNone(normalize_mobile(""))
