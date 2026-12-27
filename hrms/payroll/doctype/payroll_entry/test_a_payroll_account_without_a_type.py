# //// Neoffice — added file (no upstream equivalent): a payroll account without a type on Frappe 16.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: GNU General Public License v3. See license.txt
"""A payroll runs on a payable account that has no type, from its submission to its cancellation.

Frappe 15 refuses a payroll account that has a type, Frappe 16 asked for the type « Payable »: a site that moved up kept
its account as it was, and its first payroll was refused. PayrollEntry.validate_payroll_payable_account accepts it again.
The account here is the one of a Swiss chart: an asset, without a type.
"""

from unittest.mock import patch

import frappe
from frappe.tests.roles import as_role
from frappe.utils import flt, getdate, nowdate

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.payroll.doctype.payroll_entry import test_payroll_entry as payroll
from hrms.payroll.doctype.payroll_entry.payroll_entry import get_start_end_dates
from hrms.tests.test_utils import create_department
from hrms.tests.utils import HRMSTestSuite, make_user

COMPANY = "_Test Company"
BY_EMPLOYEE = "process_payroll_accounting_entry_based_on_employee"


class TestAPayrollAccountWithoutAType(HRMSTestSuite):
	def setUp(self):
		payroll.TestPayrollEntry.setUp(self)
		self.enterContext(patch("frappe.sendmail"))
		self.account = (
			frappe.get_doc(
				{
					"doctype": "Account",
					"account_name": "_Test Salaries Clearing",
					"parent_account": "Current Assets - _TC",
					"company": COMPANY,
				}
			)
			.insert()
			.name
		)
		frappe.db.set_value("Company", COMPANY, "default_payroll_payable_account", self.account)
		self.company = frappe.get_doc("Company", COMPANY)
		self.department = create_department("Paid Through An Account Without A Type")
		self.hr = make_user("payroll-without-a-type@example.com", "HR Manager")
		self.dates = get_start_end_dates("Monthly", nowdate())

	def _employee(self, who):
		employee = make_employee(
			f"{who}-without-a-type@example.com", company=COMPANY, department=self.department
		)
		payroll.setup_salary_structure(employee, self.company)
		return employee

	def _booked(self):
		"""The payroll as HR runs it: submitted, its slips submitted and booked."""
		entry = payroll.get_payroll_entry(
			start_date=self.dates.start_date,
			end_date=self.dates.end_date,
			payable_account=self.account,
			currency=self.company.default_currency,
			company=COMPANY,
			department=self.department,
			cost_center="Main - _TC",
			payment_account="Cash - _TC",
		)
		with as_role(self.hr):
			entry.submit()
			entry.submit_salary_slips()
		entry.reload()
		return entry

	def _paid(self, entry, **which):
		"""HR makes the bank entry, the accountant submits it."""
		with as_role(self.hr):
			paid = entry.make_bank_entry(**which)
		with as_role("head_accountant"):
			paid = frappe.get_doc("Journal Entry", paid.name)
			paid.update({"cheque_no": "123456", "cheque_date": nowdate()})
			paid.submit()
		return paid

	def _net(self, entry, **which):
		slips = frappe.get_all("Salary Slip", {"payroll_entry": entry.name, **which}, pluck="net_pay")
		self.assertTrue(slips)
		return flt(sum(slips), 2)

	def _owed(self):
		"""What the account still owes the employees."""
		rows = frappe.get_all(
			"GL Entry",
			{"account": self.account, "is_cancelled": 0},
			["debit", "credit", "party_type", "party"],
		)
		self.parties = {(row.party_type, row.party) for row in rows if row.party}
		return flt(sum(row.credit - row.debit for row in rows), 2)

	def test_only_an_account_of_another_type_is_refused(self):
		entry = frappe.new_doc("Payroll Entry", payroll_payable_account=self.account)
		for accepted in ("", None, "Payable"):
			with self.subTest(account_type=accepted):
				frappe.db.set_value("Account", self.account, "account_type", accepted)
				entry.validate_payroll_payable_account()
		for refused in ("Bank", "Cash", "Receivable", "Tax", "Expense Account"):
			with self.subTest(account_type=refused):
				frappe.db.set_value("Account", self.account, "account_type", refused)
				self.assertRaises(frappe.ValidationError, entry.validate_payroll_payable_account)

	def _a_payroll_is_booked_paid_and_cancelled(self):
		employee = self._employee("paid")
		entry = self._booked()
		self.assertEqual(self._owed(), self._net(entry))
		self._paid(entry)
		self.assertEqual(self._owed(), 0)
		# an account without a type is no party account: nothing goes to the payment ledger
		self.assertFalse(frappe.get_all("Payment Ledger Entry", {"account": self.account}))
		parties = self.parties

		with as_role(self.hr):
			entry.cancel()
		self.assertEqual(entry.status, "Cancelled")
		self.assertEqual(self._owed(), 0)
		self.assertFalse(frappe.get_all("GL Entry", {"account": self.account, "is_cancelled": 0}))
		self.assertEqual(len(payroll.get_linked_journal_entries(entry.name, docstatus=2)), 2)
		self.assertFalse(frappe.get_all("Salary Slip", {"payroll_entry": entry.name}))
		return employee, parties

	@HRMSTestSuite.change_settings("Payroll Settings", {BY_EMPLOYEE: 0})
	def test_a_payroll_is_booked_paid_and_cancelled(self):
		_employee, parties = self._a_payroll_is_booked_paid_and_cancelled()
		self.assertEqual(parties, set())

	@HRMSTestSuite.change_settings("Payroll Settings", {BY_EMPLOYEE: 1})
	def test_a_payroll_booked_by_employee_is_booked_paid_and_cancelled(self):
		employee, parties = self._a_payroll_is_booked_paid_and_cancelled()
		self.assertEqual(parties, {("Employee", employee)})

	def _a_withheld_salary_is_released(self):
		self._employee("colleague")
		held = self._employee("withheld")
		withholding = frappe.get_doc(
			{
				"doctype": "Salary Withholding",
				"employee": held,
				"from_date": getdate(self.dates.start_date),
				"number_of_withholding_cycles": 1,
			}
		)
		with as_role(self.hr):
			withholding.insert()
			withholding.submit()

		entry = self._booked()
		withheld = self._net(entry, status="Withheld")
		self._paid(entry)
		self.assertEqual(self._owed(), withheld)

		released = self._paid(entry, for_withheld_salaries=1)
		self.assertEqual(self._owed(), 0)
		self.assertFalse(frappe.get_all("Salary Slip", {"payroll_entry": entry.name, "status": "Withheld"}))

		with as_role("head_accountant"):
			frappe.get_doc("Journal Entry", released.name).cancel()
		self.assertEqual(self._owed(), withheld)
		self.assertEqual(self._net(entry, status="Withheld"), withheld)

	@HRMSTestSuite.change_settings("Payroll Settings", {BY_EMPLOYEE: 0})
	def test_a_withheld_salary_is_released_then_held_again(self):
		self._a_withheld_salary_is_released()

	@HRMSTestSuite.change_settings("Payroll Settings", {BY_EMPLOYEE: 1})
	def test_a_withheld_salary_booked_by_employee_is_released_then_held_again(self):
		self._a_withheld_salary_is_released()
