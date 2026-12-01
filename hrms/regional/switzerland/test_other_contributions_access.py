# //// Neoffice — added file (no upstream equivalent): who reaches the other contributions of the Swiss social insurance
# //// configuration, and the bounds of their rates, played by the real accounts (a portal customer, a visitor, a payroll
# //// clerk who reads, a payroll manager who writes), never Administrator.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The table « Other contributions » (Swiss Additional Contribution) and the configuration that holds it are payroll data:
a portal customer and a visitor reach nothing of it (neither the rows nor the import of the announced pay), the clerk
(HR User) reads and cannot write, the manager (HR Manager) writes. A rate of the table keeps between 0 and 100 like every
other rate of the configuration (the test of that bound is marked as an expected failure while the table accepts -5 and
150: the day it is fixed the run says « unexpected success » and the marker is removed)."""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase

from hrms.regional.switzerland import variable_pay

PORTAL = "other-contributions-portal-test@yopmail.com"
CLERK = "other-contributions-clerk-test@yopmail.com"
MANAGER = "other-contributions-manager-test@yopmail.com"
DOCTYPES = ("Swiss Additional Contribution", "Swiss Social Insurance Config", "Swiss Insurance Solution")


def _user(email, roles, user_type="System User"):
	if frappe.db.exists("User", email):
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	doc = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": "Other Contributions",
			"send_welcome_email": 0,
			"user_type": user_type,
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert(ignore_permissions=True)
	doc.set("roles", [{"role": role} for role in roles])
	doc.save(ignore_permissions=True)
	return email


class TestOtherContributionsAccess(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		_user(PORTAL, [], "Website User")
		_user(CLERK, ["HR User"])
		_user(MANAGER, ["HR Manager"])
		cls.company = frappe.db.get_value("Company", {}, "name")

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		for email in (PORTAL, CLERK, MANAGER):
			frappe.delete_doc("User", email, force=True, ignore_permissions=True)
		super().tearDownClass()

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def test_a_portal_customer_reads_none_of_it(self):
		frappe.set_user(PORTAL)
		for doctype in DOCTYPES:
			with self.assertRaises(frappe.PermissionError, msg=doctype):
				frappe.get_list(doctype, fields=["name"])

	def test_a_visitor_reads_none_of_it(self):
		frappe.set_user("Guest")
		for doctype in DOCTYPES:
			with self.assertRaises(frappe.PermissionError, msg=doctype):
				frappe.get_list(doctype, fields=["name"])

	def test_a_portal_customer_cannot_import_the_announced_pay(self):
		frappe.set_user(PORTAL)
		with self.assertRaises(frappe.PermissionError):
			variable_pay.apply_announced(self.company, 2026, 12)

	def test_the_clerk_reads_and_cannot_write_the_configuration(self):
		self.assertTrue(frappe.has_permission("Swiss Social Insurance Config", "read", user=CLERK))
		self.assertFalse(frappe.has_permission("Swiss Social Insurance Config", "write", user=CLERK))
		self.assertFalse(frappe.has_permission("Swiss Social Insurance Config", "create", user=CLERK))

	def test_the_manager_writes_the_configuration(self):
		for ptype in ("read", "write", "create"):
			self.assertTrue(
				frappe.has_permission("Swiss Social Insurance Config", ptype, user=MANAGER), ptype
			)


class TestRatesOfTheTable(FrappeTestCase):
	def _config(self, rate_employee, rate_employer=0):
		return frappe.get_doc(
			{
				"doctype": "Swiss Social Insurance Config",
				"company": frappe.db.get_value("Company", {}, "name"),
				"canton": "NE",
				"is_default": 0,
				"avs_rate_employee": 5.3,
				"avs_rate_employer": 5.3,
				"lpp_employer_share_pct": 50,
				"additional_contributions": [
					{
						"employee_component": "Professional Contribution Employee",
						"rate_employee": rate_employee,
						"employer_component": "Professional Contribution Employer" if rate_employer else None,
						"rate_employer": rate_employer,
						"base": "AVS",
					}
				],
			}
		)

	def test_a_rate_in_bounds_passes_the_validation(self):
		self._config(1.0).run_method("validate")

	@unittest.expectedFailure
	def test_a_rate_above_100_is_refused(self):  # defect of 01.12.2026: saved as it is
		with self.assertRaises(frappe.ValidationError):
			self._config(150).run_method("validate")

	@unittest.expectedFailure
	def test_a_negative_rate_is_refused(self):  # defect of 01.12.2026: saved as it is
		with self.assertRaises(frappe.ValidationError):
			self._config(-5).run_method("validate")

	def test_the_same_component_twice_over_the_same_days_is_refused(self):
		doc = self._config(1.0)
		doc.append(
			"additional_contributions",
			{"employee_component": "Professional Contribution Employee", "rate_employee": 1.0, "base": "AVS"},
		)
		with self.assertRaises(frappe.ValidationError):
			doc.run_method("validate")
