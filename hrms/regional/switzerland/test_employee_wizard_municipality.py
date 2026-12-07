# //// Neoffice — added file (no upstream equivalent): the hiring wizard asks for the municipality a resident taxed at
# //// source lives in (07.12.2026).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The hiring wizard asks for the BFS number of the municipality of residence.

The salary declaration declares a resident's source tax under the municipality they live in, and the send refuses a
resident taxed at source without its number (odoo_relay). The wizard did not ask for it: every new hire taxed at
source waited for someone to open the record. It is now asked, kept on the record, given back when a record is
finished, and never written for a cross-border commuter or for someone taxed ordinarily. The acts are played by an
HR manager, never by Administrator.

    bench --site prodclone.local run-tests --module hrms.regional.switzerland.test_employee_wizard_municipality
"""

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from hrms.regional.switzerland import employee_wizard as wizard

MANAGER = "wizard-municipality-manager@yopmail.com"
PREFIX = "Wizard Municipality Test "
FIELD = "ch_qst_municipality"


class TestTheNumberAsked(FrappeTestCase):
	"""What the wizard keeps of what it was told, before anything is written."""

	def test_a_resident_taxed_at_source_keeps_the_number_without_its_spaces(self):
		self.assertEqual(wizard._municipality_of({"qst_subject": 1, "qst_municipality": " 5 586 "}), "5586")
		self.assertEqual(wizard._municipality_of({"qst_subject": 1, "qst_municipality": "351"}), "351")

	def test_nobody_else_gets_one(self):
		self.assertIsNone(wizard._municipality_of({"qst_subject": 0, "qst_municipality": "5586"}))
		self.assertIsNone(
			wizard._municipality_of({"qst_subject": 1, "is_cross_border": 1, "qst_municipality": "6621"}),
			"a cross-border commuter is declared under the workplace",
		)
		self.assertIsNone(wizard._municipality_of({"qst_subject": 1}), "not given: it can wait")

	def test_anything_but_one_to_four_digits_is_refused(self):
		for wrong in ("55861", "Lausanne", "55-86"):
			with self.subTest(number=wrong), self.assertRaises(frappe.ValidationError):
				wizard._municipality_of({"qst_subject": 1, "qst_municipality": wrong})


class TestTheRecordKeepsIt(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		if not frappe.db.exists("User", MANAGER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": MANAGER,
					"first_name": "wizard-municipality-manager",
					"send_welcome_email": 0,
					"roles": [{"role": "HR Manager"}],
				}
			).insert(ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit
		cls.company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value(
			"Company", {}, "name"
		)
		cls.gender = (frappe.get_all("Gender", pluck="name", limit=1) or [None])[0]

	@classmethod
	def tearDownClass(cls):
		# create_employee and complete_employee commit: what they made is removed by name
		frappe.set_user("Administrator")
		for name in frappe.get_all("Employee", filters={"first_name": ["like", f"{PREFIX}%"]}, pluck="name"):
			if frappe.db.exists("DocType", "Swissdec EMA Notification"):
				frappe.db.delete("Swissdec EMA Notification", {"employee": name})
			for doctype in ("Leave Allocation", "Salary Structure Assignment"):
				frappe.db.delete(doctype, {"employee": name})
			frappe.delete_doc("Employee", name, force=1, ignore_permissions=True)
		if frappe.db.exists("User", MANAGER):
			# a new desk account is given the site's default company by itself: its permission goes with it
			frappe.db.delete("User Permission", {"user": MANAGER})
			frappe.delete_doc("User", MANAGER, force=1, ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		if not (self.company and self.gender):
			self.skipTest("no company or no gender on this site")
		if not frappe.get_meta("Employee").has_field(FIELD):
			self.skipTest("the municipality field is made by the Swiss setup (after_migrate)")

	def hire(self, first_name, **values):
		data = {
			"first_name": f"{PREFIX}{first_name}",
			"last_name": "Resident",
			"gender": self.gender,
			"date_of_birth": "1990-03-01",
			"date_of_joining": "2026-11-01",
			"company": self.company,
			"nationality": "Portugal",
			"permit_type": "Permit B (Residence)",
			"canton": "VD",
			"residence_canton": "VD",
			"qst_subject": 1,
			"tariff_letter": "A",
			"marital_status": "Single",
			"vacation_days": 0,
			**values,
		}
		with as_role(MANAGER):
			return wizard.create_employee(data)["employee"]

	def test_a_new_hire_taxed_at_source_is_created_with_the_number(self):
		employee = self.hire("Ana", qst_municipality="5586")
		self.assertEqual(frappe.db.get_value("Employee", employee, FIELD), "5586")

	def test_a_cross_border_commuter_and_a_swiss_are_created_without_one(self):
		commuter = self.hire(
			"Luca",
			nationality="Italy",
			permit_type="Permit G (Cross-border)",
			is_cross_border=1,
			residence_country="IT",
			qst_municipality="5586",
		)
		swiss = self.hire(
			"Léa",
			nationality="Switzerland",
			permit_type="Swiss Citizen",
			qst_subject=0,
			tariff_letter=None,
			qst_municipality="5586",
		)
		self.assertFalse(frappe.db.get_value("Employee", commuter, FIELD))
		self.assertFalse(frappe.db.get_value("Employee", swiss, FIELD))

	def test_a_wrong_number_creates_nobody(self):
		with self.assertRaises(frappe.ValidationError):
			self.hire("Rui", qst_municipality="55861")
		self.assertFalse(frappe.db.exists("Employee", {"first_name": f"{PREFIX}Rui"}))

	def test_finishing_a_record_gives_the_number_back_and_a_blank_never_erases_it(self):
		employee = self.hire("Inês", qst_municipality="5586")
		with as_role(MANAGER):
			known = wizard.employee_to_finish(employee)["data"]
			self.assertEqual(known.get("qst_municipality"), "5586")
			# The wizard sends what it knows back, the number left empty this time
			wizard.complete_employee(employee, {**known, "qst_subject": 1, "qst_municipality": ""})
		self.assertEqual(frappe.db.get_value("Employee", employee, FIELD), "5586")
		with as_role(MANAGER):
			wizard.complete_employee(employee, {**known, "qst_subject": 1, "qst_municipality": "5642"})
		self.assertEqual(frappe.db.get_value("Employee", employee, FIELD), "5642")
