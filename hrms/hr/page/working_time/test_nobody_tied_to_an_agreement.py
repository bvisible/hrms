# //// Neoffice — added file (no upstream equivalent): the working time's empty screens lead to the labour agreements.
# Copyright (c) 2026, Neoffice and contributors
# For license information, please see license.txt

"""Nobody is tied to a labour agreement: whoever keeps the agreements opens them from the screen that says so, the others read it."""

import unittest
from pathlib import Path

SOURCE = (Path(__file__).parent / "working_time.js").read_text(encoding="utf-8")
SAID = "No active employee is tied to a labour agreement"


class TestNobodyIsTiedToAnAgreement(unittest.TestCase):
	def test_it_is_said_once_with_its_door(self):
		self.assertEqual(SOURCE.count(SAID), 1)
		self.assertEqual(SOURCE.count("this.nobody_tied()"), 2, "the weeks and the statements say it alike")
		piece = SOURCE[SOURCE.index("nobody_tied() {") :][:900]
		self.assertIn('frappe.model.can_write("Labour Agreement")', piece)
		self.assertIn('frappe.set_route("List", "Labour Agreement")', SOURCE)


if __name__ == "__main__":
	unittest.main()
