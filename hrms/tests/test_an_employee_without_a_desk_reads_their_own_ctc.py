# //// Neoffice — added file (no upstream equivalent)
# Copyright (c) 2026, Neoffice and contributors
# See license.txt
"""Upstream 16.62 reads the CTC of an employee at permission level 1, for HR and the Employee role. The User Type
« Employee Self Service » (an employee without a desk) gives its own role alone, so their own CTC
read 0 in the phone app."""

import frappe
from frappe.client import get as client_get

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.setup import restrict_employee_ctc
from hrms.tests.utils import HRMSTestSuite

USER = "test_ctc_without_a_desk@example.com"
OTHER = "test_ctc_of_somebody_else@example.com"


class TestAnEmployeeWithoutADeskReadsTheirOwnCTC(HRMSTestSuite):
	def setUp(self):
		self.employee = make_employee(USER, company="_Test Company", create_user_permission=1)
		self.other = make_employee(OTHER, company="_Test Company", create_user_permission=1)
		for employee in (self.employee, self.other):
			frappe.db.set_value("Employee", employee, {"ctc": 78000, "salary_currency": "INR"})

		user = frappe.get_doc("User", USER)
		user.user_type = "Employee Self Service"
		user.save()
		restrict_employee_ctc()
		frappe.clear_cache(doctype="Employee")
		frappe.clear_cache(user=USER)

	def test_their_own_ctc_is_read(self):
		with self.set_user(USER):
			self.assertEqual(
				[r for r in frappe.get_roles() if r.startswith("Employee")], ["Employee Self Service"]
			)
			self.assertEqual(client_get("Employee", self.employee).get("ctc"), 78000)

	def test_the_ctc_of_somebody_else_is_not(self):
		with self.set_user(USER):
			self.assertRaises(frappe.PermissionError, client_get, "Employee", self.other)

	def test_their_own_ctc_is_not_written(self):
		with self.set_user(USER):
			doc = frappe.get_doc("Employee", self.employee)
			doc.ctc = 99000
			doc.save()
		self.assertEqual(frappe.db.get_value("Employee", self.employee, "ctc"), 78000)
