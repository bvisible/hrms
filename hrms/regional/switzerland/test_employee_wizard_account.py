# //// Neoffice — added file (no upstream equivalent): the hiring wizard on a site without the Swiss payroll, and the
# //// question of the account on its last page (29.12.2026).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import frappe

from hrms.regional.switzerland import employee_wizard
from hrms.regional.switzerland.test_company_setup import SiteSafeTestCase

CONFIG = "Swiss Social Insurance Config"
SCRIPT = (
	Path(__file__).parents[2] / "payroll" / "page" / "swiss_employee_wizard" / "swiss_employee_wizard.test.js"
)
RESIDENT = {"permit_type": "Permit B (Residence)", "residence_canton": "GE", "marital_status": "Single"}


class TestTheWizardWithoutThePayroll(SiteSafeTestCase):
	"""The wizard opens on every site: it asks and says what only the payroll reads where the payroll runs."""

	def test_the_defaults_say_whether_the_payroll_runs_for_the_company(self):
		runs = bool(frappe.db.count(CONFIG, {"company": self.company}))
		self.assertIs(employee_wizard.wizard_defaults(self.company)["payroll"], runs)
		# Rolled back with the test.
		frappe.db.delete(CONFIG, {"company": self.company})
		self.assertIs(employee_wizard.wizard_defaults(self.company)["payroll"], False)

	def test_nobody_is_told_to_import_tariffs_no_payroll_will_read(self):
		def said(runs):
			with (
				patch.object(employee_wizard, "_payroll_runs", return_value=runs),
				patch.object(employee_wizard, "tariff_code_exists", return_value=False),
			):
				return employee_wizard.suggest_source_tax({**RESIDENT, "company": self.company})

		with_payroll, without = said(True), said(False)
		# The situation is said either way; the tariffs to import, only where they are read.
		self.assertTrue(with_payroll["qst_subject"] and without["qst_subject"])
		self.assertEqual(with_payroll["tariff_code"], without["tariff_code"])
		self.assertEqual(len(with_payroll["notes"]), len(without["notes"]) + 1)


class TestWhatIsWrongIsSaidAtOnce(SiteSafeTestCase):
	"""Each page asks the server what is wrong before the next one opens: a date of birth to come, a wrong IBAN and a
	negative salary went to the last button."""

	needs_company = False

	def _wrong(self, **data):
		return [one["field"] for one in employee_wizard.wrong_answers(frappe.as_json(data))]

	def test_each_wrong_answer_names_its_field(self):
		tomorrow = frappe.utils.add_days(frappe.utils.today(), 1)
		self.assertEqual(self._wrong(date_of_birth=tomorrow), ["date_of_birth"])
		self.assertEqual(
			self._wrong(date_of_birth="1990-05-04", date_of_joining="1989-01-01"), ["date_of_joining"]
		)
		self.assertEqual(
			self._wrong(avs_number="756.1234.5678.90", iban="CH00 0000 0000 0000 0000 0", base=-100),
			["avs_number", "iban", "base"],
		)

	def test_right_answers_and_empty_ones_are_let_through(self):
		right = {
			"date_of_birth": "1990-05-04",
			"date_of_joining": "2027-01-01",
			"avs_number": "756.9217.0769.85",
			"iban": "CH93 0076 2011 6238 5295 7",
			"base": 5200,
		}
		self.assertEqual(self._wrong(**right), [])
		self.assertEqual(self._wrong(first_name="Marc", iban="", avs_number=None), [])

	def test_the_last_button_refuses_the_same_and_creates_nobody(self):
		before = frappe.db.count("Employee")
		with self.assertRaises(frappe.ValidationError):
			employee_wizard.create_employee({"first_name": "Marc", "base": -100, "qst_subject": 0})
		self.assertEqual(frappe.db.count("Employee"), before)


class TestTheWizardsPage(SiteSafeTestCase):
	needs_company = False

	def test_what_the_page_asks_and_its_last_question(self):
		node = shutil.which("node")
		if not node:
			self.skipTest("node is not installed")
		run = subprocess.run(
			[node, "--test", str(SCRIPT)], capture_output=True, text=True, timeout=120, check=False
		)
		self.assertEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-2000:])
