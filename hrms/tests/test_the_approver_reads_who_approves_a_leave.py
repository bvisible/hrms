# //// Neoffice — added file (no upstream equivalent)
# Who may read the approvers of an employee's leave: the phone app asks for them when a request opens, the approver's included
# (neoffice-maintenance#3360), and an account with no part in the leave must not (neoffice-maintenance#742).

import frappe
from frappe.core.doctype.user_permission.test_user_permission import create_user
from frappe.tests.utils import FrappeTestCase

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.api import get_leave_approval_details

APPROVER = "leave-details-approver@example.com"
COLLEAGUE = "leave-details-colleague@example.com"
PERSON = "leave-details-person@example.com"
OTHER_APPROVER = "leave-details-other-approver@example.com"


class TestTheApproverReadsWhoApprovesALeave(FrappeTestCase):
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
		for email in (APPROVER, OTHER_APPROVER):
			create_user(email, "Leave Approver")
		self.employee = make_employee(PERSON, company="_Test Company")
		frappe.db.set_value("Employee", self.employee, "leave_approver", APPROVER)
		frappe.clear_document_cache("Employee", self.employee)
		# a colleague is an employee like any other: the desk keeps the account to its own Employee
		make_employee(COLLEAGUE, company="_Test Company", create_user_permission=1)

	def test_the_approver_reads_the_approvers_of_the_team_without_reading_the_employee(self):
		frappe.set_user(APPROVER)
		self.assertFalse(frappe.has_permission("Employee", "read", self.employee))
		details = get_leave_approval_details(self.employee)
		self.assertEqual(details["leave_approver"], APPROVER)
		self.assertIn(APPROVER, [approver["name"] for approver in details["department_approvers"]])

	def test_the_employee_reads_their_own(self):
		frappe.set_user(PERSON)
		self.assertEqual(get_leave_approval_details(self.employee)["leave_approver"], APPROVER)

	def test_an_account_with_no_part_in_the_leave_is_refused(self):
		for account in (OTHER_APPROVER, COLLEAGUE, "Guest"):
			frappe.set_user(account)
			with self.assertRaises(frappe.PermissionError, msg=account):
				get_leave_approval_details(self.employee)
