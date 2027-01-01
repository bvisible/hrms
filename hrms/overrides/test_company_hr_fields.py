# //// Neoffice — added file (no upstream equivalent): what HR may change on a company, and what it may not.
# Copyright (c) 2027, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import json

import frappe
from frappe.client import set_value
from frappe.model.rename_doc import rename_doc
from frappe.permissions import get_doc_permissions
from frappe.tests.roles import without_right
from frappe.utils import add_days, getdate

from erpnext.controllers.accounts_controller import update_company_master_and_address

from hrms.overrides import company_hr_fields
from hrms.regional.switzerland.company_setup import _check_permissions
from hrms.regional.switzerland.test_company_setup import SiteSafeTestCase

CONTACT = "ch_contact_person"


def an_account(*roles):
	"""A person of the desk who holds these roles alone. Rolled back with the test."""
	user = frappe.new_doc("User")
	user.update(
		{
			"email": f"hr-{frappe.generate_hash(length=8)}@example.com",
			"first_name": "Julie",
			"send_welcome_email": 0,
		}
	)
	user.flags.no_welcome_mail = True
	user.append_roles(*roles)
	user.insert(ignore_permissions=True)
	return user.name


class TestCompanyHRFields(SiteSafeTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(frappe.set_user, "Administrator")
		# ERPNext 16 gives this right, and a site that keeps its own list of rights got it from the climb to 16
		self.assertIn(
			"HR Manager",
			{row.role for row in frappe.get_meta("Company").permissions if row.write},
			"the right under test",
		)
		self.hr = an_account("HR Manager")

	def stored(self, field):
		return frappe.db.get_value("Company", self.company, field)

	def as_the_form_sends_it(self, **changes):
		"""The whole record through JSON, as the form of the desk saves it."""
		doc = json.loads(frappe.as_json(frappe.get_doc("Company", self.company)))
		doc.update(changes)
		return frappe.get_doc(doc)

	def test_hr_saves_its_own_fields_from_the_form(self):
		holidays = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": f"Jours fériés {frappe.generate_hash(length=6)}",
				"from_date": f"{getdate().year}-01-01",
				"to_date": f"{getdate().year}-12-31",
			}
		).insert()
		frappe.set_user(self.hr)
		self.as_the_form_sends_it(**{CONTACT: "Julie Perrin", "default_holiday_list": holidays.name}).save()
		self.assertEqual(self.stored(CONTACT), "Julie Perrin")
		self.assertEqual(self.stored("default_holiday_list"), holidays.name)

	def test_hr_changes_nothing_else(self):
		account = frappe.db.get_value(
			"Account", {"company": self.company, "is_group": 0, "root_type": "Income"}, "name"
		)
		frozen = str(add_days(getdate(), -30))
		frappe.set_user(self.hr)
		for field, value in (
			("default_income_account", account),
			("phone_no", "+41 21 555 01 02"),
			("accounts_frozen_till_date", frozen),
		):
			before = self.stored(field)
			with self.subTest(field=field):
				self.assertNotEqual(str(before), value)
				with self.assertRaises(frappe.PermissionError):
					self.as_the_form_sends_it(**{field: value}).save()
				with self.assertRaises(frappe.PermissionError):
					set_value("Company", self.company, field, value)
				self.assertEqual(self.stored(field), before)

	def test_a_field_of_hr_does_not_carry_another_one_with_it(self):
		frappe.set_user(self.hr)
		with self.assertRaises(frappe.PermissionError):
			self.as_the_form_sends_it(**{CONTACT: "Julie Perrin", "email": "compta@example.com"}).save()
		self.assertNotEqual(self.stored(CONTACT), "Julie Perrin")
		said = " ".join(str(m.get("message")) for m in frappe.get_message_log())
		self.assertIn(frappe._(frappe.get_meta("Company").get_label("email")), said)

	def test_a_company_saved_as_it_stands_is_no_refusal(self):
		holidays = self.stored("default_holiday_list")
		frappe.set_user(self.hr)
		self.as_the_form_sends_it().save()
		set_value("Company", self.company, "default_holiday_list", holidays)
		self.assertEqual(self.stored("default_holiday_list"), holidays)
		# the question asked before any change is still answered no: the methods that write by themselves stay closed
		self.assertFalse(frappe.has_permission("Company", "write", doc=self.company))

	def test_the_question_can_be_asked_about_the_record_as_it_would_be(self):
		frappe.set_user(self.hr)
		for field, value, may in ((CONTACT, "Julie Perrin", True), ("phone_no", "+41 21 555 01 02", False)):
			doc = frappe.get_doc("Company", self.company)
			doc.update({field: value})
			with self.subTest(field=field):
				self.assertEqual(bool(frappe.has_permission("Company", "write", doc=doc)), may)

	def test_a_method_that_writes_the_company_by_itself_is_closed_to_hr(self):
		frappe.set_user(self.hr)
		self.assertFalse(frappe.has_permission("Company", "write", doc=self.company))
		with self.assertRaises(frappe.ValidationError):
			rename_doc("Company", self.company, f"{self.company} 2")
		self.assertTrue(frappe.db.exists("Company", self.company))
		# a document HR may change, so that the question reaches the company
		leave = frappe.db.get_value("Leave Type", {}, "name")
		self.assertTrue(frappe.has_permission("Leave Type", "write", doc=leave))
		before = self.stored("phone_no")
		with self.assertRaisesRegex(
			frappe.ValidationError, frappe._("You don't have permission to update Company details")[:30]
		):
			update_company_master_and_address(
				"Leave Type", leave, self.company, {"phone_no": "+41 21 555 01 02"}
			)
		self.assertEqual(self.stored("phone_no"), before)

	def test_the_payroll_setup_stays_open_to_hr(self):
		frappe.set_user(self.hr)
		self.assertTrue(company_hr_fields.may_write(self.company))
		if frappe.has_permission("Swiss Social Insurance Config", "write"):
			_check_permissions(self.company, write=True)
		with without_right("Company", "write"):
			self.assertFalse(company_hr_fields.may_write(self.company), "the right taken away from HR")
		frappe.set_user("Administrator")
		other = an_account("Sales User")
		frappe.set_user(other)
		self.assertFalse(company_hr_fields.may_write(self.company))
		with self.assertRaises(frappe.PermissionError):
			company_hr_fields.check_may_write(self.company)

	def test_who_holds_the_right_by_another_role_keeps_the_whole_company(self):
		both = an_account("HR Manager", "Accounts Manager")
		frappe.set_user(both)
		self.assertTrue(frappe.has_permission("Company", "write", doc=self.company))
		self.as_the_form_sends_it(phone_no="+41 21 555 01 02").save()
		self.assertEqual(self.stored("phone_no"), "+41 21 555 01 02")

	def test_the_form_is_told_the_fields_and_keeps_its_button(self):
		frappe.set_user(self.hr)
		doc = frappe.get_doc("Company", self.company)
		doc.run_method("onload")
		told = doc.get("__onload").hr_fields
		self.assertIn(CONTACT, told)
		self.assertIn("default_payroll_payable_account", told)
		self.assertIn("default_holiday_list", told)
		for field in (
			"company_name",
			"default_income_account",
			"default_bank_account",
			"accounts_frozen_till_date",
		):
			self.assertNotIn(field, told)
		self.assertTrue(get_doc_permissions(doc).get("write"))
		frappe.set_user("Administrator")
		doc = frappe.get_doc("Company", self.company)
		doc.run_method("onload")
		self.assertNotIn("hr_fields", doc.get("__onload") or {})
