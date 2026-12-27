# //// Neoffice — added file (no upstream equivalent)
# A company that never chose a holiday list approves its team's leaves. Seen on 27.12.2026 from the planning of a hair salon,
# on Frappe 15 and 16: « No Holiday List was found for Employee … » at every absence, while the leave counts every day.

from unittest.mock import patch

import frappe
from frappe.core.doctype.user_permission.test_user_permission import create_user
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate, nowdate

from erpnext.setup.doctype.employee.test_employee import make_employee

APPROVER = "no-holiday-list-approver@example.com"
PERSON = "no-holiday-list-person@example.com"
LEAVE = "hrms.hr.doctype.leave_application.leave_application"


class TestALeaveIsApprovedWhereTheCompanyHasNoHolidayList(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		# what make_employee writes on a person, on a site set up in another language than English
		for doctype, field, name in (
			("Gender", "gender", "Female"),
			("Employment Type", "employee_type_name", "Intern"),
		):
			if not frappe.db.exists(doctype, name):
				frappe.get_doc({"doctype": doctype, field: name}).insert(ignore_permissions=True)
		company = "_Test Company"
		if not frappe.db.exists("Company", company):
			company = frappe.db.get_value("Company", {"is_group": 0}, "name")
		create_user(APPROVER, "Leave Approver")
		self.employee = make_employee(PERSON, company=company)
		frappe.db.set_value("Employee", self.employee, {"leave_approver": APPROVER, "holiday_list": None})
		frappe.db.set_value("Company", company, "default_holiday_list", None)
		if frappe.db.table_exists("Holiday List Assignment"):  # where hrms 16 reads it
			frappe.db.delete("Holiday List Assignment", {"assigned_to": ["in", [company, self.employee]]})
		frappe.clear_document_cache("Employee", self.employee)
		frappe.clear_document_cache("Company", company)
		self.company = company
		# the tests share the person: each has its own days, two months apart
		tests = self.__class__.__dict__
		mine = sorted(name for name in tests if name.startswith("test_")).index(self._testMethodName)
		self.first = getdate(add_days(nowdate(), 20 + 60 * mine))

	def leave_type(self, include_holiday):
		name = f"_Test No Holiday List {include_holiday}"
		if not frappe.db.exists("Leave Type", name):
			frappe.get_doc(
				{
					"doctype": "Leave Type",
					"leave_type_name": name,
					"include_holiday": include_holiday,
					"allow_negative": 1,
				}
			).insert(ignore_permissions=True)
		return name

	def asked(self, include_holiday=1):
		return frappe.get_doc(
			{
				"doctype": "Leave Application",
				"employee": self.employee,
				"company": self.company,
				"leave_type": self.leave_type(include_holiday),
				"from_date": self.first,
				"to_date": add_days(self.first, 2),
				"posting_date": nowdate(),
				"leave_approver": APPROVER,
				"status": "Open",
			}
		).insert(ignore_permissions=True)

	def approve(self, leave):
		with self.set_user(APPROVER):
			leave = frappe.get_doc("Leave Application", leave.name)
			leave.status = "Approved"
			leave.submit()
		return sorted(
			frappe.get_all(
				"Leave Ledger Entry",
				filters={"transaction_name": leave.name},
				fields=["from_date", "to_date", "leaves", "holiday_list"],
			),
			key=lambda row: row.from_date,
		)

	def test_the_approver_approves_it_and_every_day_counts(self):
		rows = self.approve(self.asked())
		self.assertEqual([(row.leaves, row.holiday_list or None) for row in rows], [(-3, None)])

	def test_it_is_approved_across_the_end_of_an_allocation(self):
		allocation = frappe.get_doc(
			{
				"doctype": "Leave Allocation",
				"employee": self.employee,
				"leave_type": self.leave_type(1),
				"from_date": add_days(self.first, -30),
				"to_date": add_days(self.first, 1),
				"new_leaves_allocated": 5,
			}
		)
		allocation.insert(ignore_permissions=True)
		allocation.submit()
		self.assertEqual([row.leaves for row in self.approve(self.asked())], [-2, -1])

	def test_it_is_approved_across_the_day_the_carried_leaves_expire(self):
		with patch(f"{LEAVE}.get_allocation_expiry_for_cf_leaves", return_value=self.first):
			rows = self.approve(self.asked())
		self.assertEqual([row.leaves for row in rows], [-1, -2])

	def test_a_leave_that_leaves_the_holidays_out_still_asks_for_the_list(self):
		with self.assertRaisesRegex(frappe.ValidationError, "Holiday|fériés"):
			self.asked(include_holiday=0)
