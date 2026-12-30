# //// Neoffice — added file (no upstream equivalent): the hiring wizard on a site without the Swiss payroll, and the
# //// account every hire ends with: the record and the account are made together, or neither (30.12.2026).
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


class TestTheAccountIsMadeWithTheRecord(SiteSafeTestCase):
	"""Every employee has an account (asked on 30.12.2026). The account is the Neoffice theme's: nothing to prove without it."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if "neoffice_theme" in frappe.get_installed_apps():
			from neoffice_theme.tests.account_fixtures import the_access_templates_are_offered

			# Here and not in setUp: a site only installed gets its columns from this, and setUp disarms the commits a
			# change of the tables needs.
			the_access_templates_are_offered()
			frappe.db.commit()

	def setUp(self):
		super().setUp()
		if "neoffice_theme" not in frappe.get_installed_apps():
			self.skipTest("the account is given by neoffice_theme")
		from neoffice_theme import employee_account

		# The places of the subscription are the site's own: this is about the two being made together.
		seats = patch.object(employee_account, "seat_state", lambda: None)
		seats.start()
		self.addCleanup(seats.stop)
		invitation = patch("frappe.core.doctype.user.user.User.send_welcome_mail_to_user")
		self.invited = invitation.start()
		self.addCleanup(invitation.stop)
		self.address = f"essais+hire-{frappe.generate_hash(length=8)}@neoemail.ch"

	def _hire(self, access, **data):
		return employee_wizard.create_employee(
			frappe.as_json(
				{
					"first_name": "Marc",
					"last_name": "Gremaud",
					"gender": frappe.get_all("Gender", pluck="name", limit=1)[0],
					"date_of_birth": "1990-05-04",
					"date_of_joining": "2027-01-01",
					"company": self.company,
					"email": self.address,
					"qst_subject": 0,
					**data,
				}
			),
			access and frappe.as_json(access),
		)

	def test_the_record_and_the_account_are_made_in_one_go(self):
		made = self._hire({"kind": "office", "email": self.address})
		self.assertTrue(made["access"]["ok"], made)
		self.assertEqual(frappe.db.get_value("Employee", made["employee"], "user_id"), self.address)
		self.assertTrue(frappe.db.exists("User", self.address))
		self.invited.assert_called_once()

	def test_the_invitation_waits_when_hr_only_prepares_the_account(self):
		made = self._hire({"kind": "office", "email": self.address, "invite": 0})
		self.assertTrue(made["access"]["ok"], made)
		self.assertFalse(made["access"]["invited"])
		self.invited.assert_not_called()

	def test_an_account_refused_leaves_no_record(self):
		self.assertTrue(self._hire({"kind": "office", "email": self.address})["access"]["ok"])
		before = frappe.db.count("Employee")
		answer = self._hire({"kind": "office", "email": self.address}, first_name="Luc")
		self.assertEqual(answer["refused"]["error"], "email_taken")
		self.assertNotIn("employee", answer)
		self.assertEqual(frappe.db.count("Employee"), before)

	def test_the_address_is_refused_as_the_first_page_is_left(self):
		self._hire({"kind": "office", "email": self.address})
		data = frappe.as_json({"first_name": "Luc", "email": self.address})
		wrong = employee_wizard.wrong_answers(data, with_account=1)
		self.assertEqual([one["field"] for one in wrong], ["email"])
		self.assertEqual(wrong[0]["refusal"]["error"], "email_taken")
		# Where no account is made with the record, the address is only an address.
		self.assertEqual(employee_wizard.wrong_answers(data), [])

	def test_a_caller_that_asks_for_no_account_still_makes_the_record(self):
		"""Nora hires with this function and gives the account by the theme's own door, once told what to give."""
		made = self._hire(None)
		self.assertIsNone(made["access"])
		self.assertFalse(frappe.db.get_value("Employee", made["employee"], "user_id"))


class TestTheWizardsPage(SiteSafeTestCase):
	needs_company = False

	def test_what_the_page_asks_and_what_its_last_button_makes(self):
		node = shutil.which("node")
		if not node:
			self.skipTest("node is not installed")
		run = subprocess.run(
			[node, "--test", str(SCRIPT)], capture_output=True, text=True, timeout=120, check=False
		)
		self.assertEqual(run.returncode, 0, run.stdout[-4000:] + run.stderr[-2000:])
