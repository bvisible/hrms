# //// Neoffice — added file (no upstream equivalent): the salary payment file carries no approval, so a site that asks
# //// one before a payment goes to the bank refuses it and pays the salaries through a payment proposal.
# License: GNU General Public License v3. See license.txt

from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hrms.regional.switzerland import payment_file

HOOK = "payment_file_without_proposal"
WHY = "zz pay them through a proposal"
PAYMENTS = [{"amount": 5000}, {"amount": 4200.5}]
ASKED = []


def refuses(company, amounts, salaries):
	ASKED.append((company, amounts, salaries))
	return WHY


def lets_go(company, amounts, salaries):
	return None


def answered_by(*functions):
	real = frappe.get_hooks
	paths = [f"{__name__}.{function.__name__}" for function in functions]
	return patch(
		"frappe.get_hooks",
		side_effect=lambda hook=None, *a, **k: paths if hook == HOOK else real(hook, *a, **k),
	)


class TestTheSalaryFileAsksForAnApproval(FrappeTestCase):
	def test_the_apps_are_asked_with_the_salaries(self):
		ASKED.clear()
		with answered_by(lets_go, refuses):
			self.assertEqual(payment_file.refusal_of_the_file("Zz SA", PAYMENTS), WHY)
		self.assertEqual(ASKED, [("Zz SA", [5000, 4200.5], True)])

	def test_without_an_app_against_it_the_file_is_made(self):
		with answered_by():
			self.assertIsNone(payment_file.refusal_of_the_file("Zz SA", PAYMENTS))

	def test_a_refused_file_is_not_built(self):
		data = {"issues": [], "debtor_error": None, "file_refusal": WHY, "payments": PAYMENTS, "debtor": {}}
		with (
			patch.object(payment_file, "get_salary_payments", return_value=data),
			patch.object(payment_file, "build_pain001", side_effect=AssertionError("a file was built")),
			self.assertRaises(frappe.ValidationError) as refused,
		):
			payment_file.generate_pain001("Zz SA", 2026, 1)
		self.assertIn(WHY, str(refused.exception))

	def test_the_refusal_is_not_an_issue_of_the_salaries(self):
		# The issues stop the payment proposal too, which is the way to pay them.
		company = frappe.db.get_value("Company", {})
		with answered_by(refuses):
			data = payment_file.get_salary_payments(company, 1999, 1)
		self.assertEqual(data["file_refusal"], WHY)
		self.assertNotIn(WHY, [issue["message"] for issue in data["issues"]])
