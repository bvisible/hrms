# //// Neoffice — added file (no upstream equivalent on 15): whose leaves the leave calendar shows, and to whom.
"""The leave calendar follows the rights of the person who opens it, with "Show Leaves Of All Department Members In
Calendar" on as with it off. On, the setting opens the leaves of the reader's own department, and only those."""

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.hr.doctype.leave_application.leave_application import get_events
from hrms.tests.test_utils import create_department

COMPANY = "_Test Company"
SETTING = "show_leaves_of_all_department_members_in_calendar"
MONTH = ("2026-04-01", "2026-04-30", "[]")
OWNER = "leave-calendar-owner@example.com"
COLLEAGUE = "leave-calendar-colleague@example.com"
OTHER_DEPARTMENT = "leave-calendar-other@example.com"


class TestLeaveCalendar(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.db.rollback)
		self.addCleanup(frappe.set_user, "Administrator")
		department = create_department("Leave Calendar Test")
		other = create_department("Leave Calendar Test Two")
		# What the site calls a gender and a type of employment is its own (in French on a French one).
		plain = {"gender": frappe.db.get_value("Gender", {}, "name"), "employment_type": None}
		owner = make_employee(OWNER, COMPANY, department=department, **plain)
		make_employee(COLLEAGUE, COMPANY, department=department, **plain)
		make_employee(OTHER_DEPARTMENT, COMPANY, department=other, **plain)
		self.leave = self.a_leave_of(owner)

	def a_leave_of(self, employee):
		# The scenery only: the row a calendar reads, without the balance and the approver a request goes through.
		leave = frappe.new_doc("Leave Application")
		leave.update(
			{
				"employee": employee,
				"employee_name": "Leave Calendar Owner",
				"leave_type": "_Test Leave Type",
				"company": COMPANY,
				"from_date": "2026-04-20",
				"to_date": "2026-04-20",
				"posting_date": "2026-04-01",
				"status": "Open",
			}
		)
		leave.name = "HR-LAP-CALENDAR-TEST"
		leave.owner = OWNER
		leave.db_insert()
		return leave.name

	def shown_to(self, user):
		frappe.set_user(user)
		try:
			return [event["name"] for event in get_events(*MONTH)]
		finally:
			frappe.set_user("Administrator")

	def test_on_the_setting_shows_the_leaves_of_the_department(self):
		frappe.db.set_single_value("HR Settings", SETTING, 1)
		self.assertIn(self.leave, self.shown_to(COLLEAGUE))

	def test_on_the_setting_shows_nothing_of_another_department(self):
		frappe.db.set_single_value("HR Settings", SETTING, 1)
		self.assertNotIn(self.leave, self.shown_to(OTHER_DEPARTMENT))

	def test_an_account_without_the_right_on_leaves_is_refused(self):
		for setting in (0, 1):
			frappe.db.set_single_value("HR Settings", SETTING, setting)
			with self.subTest(setting=setting), as_role("portal_customer"):
				self.assertRaises(frappe.PermissionError, get_events, *MONTH)

	def test_a_person_always_sees_their_own_leaves(self):
		for setting in (0, 1):
			frappe.db.set_single_value("HR Settings", SETTING, setting)
			with self.subTest(setting=setting):
				self.assertIn(self.leave, self.shown_to(OWNER))
