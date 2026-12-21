# //// Neoffice — added file (no upstream equivalent)
# Rights on four whitelisted surfaces that upstream fixed on `develop` only (see NEOFFICE_FORK_MARKERS.md,
# « Security ports »): the companies of the site, the interview methods, and who may file an expense claim.

import frappe
from frappe.core.doctype.user_permission.test_user_permission import create_user
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.api import get_company_currencies
from hrms.hr.doctype.expense_claim.test_expense_claim import get_payable_account, make_expense_claim
from hrms.hr.doctype.interview.interview import (
	get_expected_skill_set,
	get_feedback,
	get_interviewer_list,
	get_interviewers,
	get_skill_wise_average_rating,
)
from hrms.hr.doctype.interview.test_interview import create_interview_and_dependencies
from hrms.tests.test_utils import create_job_applicant

NOBODY = "umrg-nobody@example.com"
WEBSITE_USER = "umrg-website@example.com"


class TestNeofficeSecurityPorts(FrappeTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")

	def test_company_currencies_follow_the_rights_of_the_caller(self):
		# a user with no right on Company used to get every company of the site
		if not frappe.db.exists("User", WEBSITE_USER):
			site_user = frappe.get_doc(
				{
					"doctype": "User",
					"email": WEBSITE_USER,
					"first_name": "umrg",
					"user_type": "Website User",
					"send_welcome_email": 0,
				}
			)
			site_user.flags.no_welcome_mail = True
			site_user.insert(ignore_permissions=True)
		frappe.set_user(WEBSITE_USER)
		self.assertRaises(frappe.PermissionError, get_company_currencies)

		# a desk user holds the select right on Company only (the Desk User role): the names, no currency, so no company
		# (the account is made by an administrator: the session still belongs to the website user here)
		frappe.set_user("Administrator")
		create_user(NOBODY, "Blogger")
		frappe.set_user(NOBODY)
		self.assertEqual(get_company_currencies(), {})

		# an employee reads the companies, as the app needs
		frappe.set_user("Administrator")
		employee = make_employee("umrg-currencies@example.com", company="_Test Company")
		user = frappe.db.get_value("Employee", employee, "user_id")
		frappe.set_user(user)
		self.assertIn("_Test Company", get_company_currencies())

	def test_an_employee_cannot_file_a_claim_for_another_employee(self):
		own = make_employee("umrg-claim-own@example.com", company="_Test Company")
		other = make_employee("umrg-claim-other@example.com", company="_Test Company")
		create_user("umrg-claim-hr@example.com", "HR User")

		def claim_for(employee):
			return make_expense_claim(
				get_payable_account("_Test Company"),
				100,
				100,
				"_Test Company",
				"Travel Expenses - _TC",
				do_not_submit=True,
				employee=employee,
			)

		claim = claim_for(other)
		frappe.set_user("umrg-claim-own@example.com")
		self.assertRaises(frappe.PermissionError, claim.validate_employee_scope)
		self.assertRaises(frappe.PermissionError, claim.insert)

		# one's own claim, and a claim filed by HR for somebody else, are not refused by the scope check
		claim_for(own).validate_employee_scope()
		frappe.set_user("umrg-claim-hr@example.com")
		claim.validate_employee_scope()

	def test_interview_methods_need_a_right_on_interviews(self):
		interview = create_interview_and_dependencies(create_job_applicant().name)
		create_user(NOBODY, "Blogger")

		# (16) an Interview Round is an Interview Type, and the interview points at it as interview_type
		# a reader with the right gets the data
		self.assertIsInstance(get_feedback(interview.name), list)
		self.assertIsInstance(get_skill_wise_average_rating(interview.name), list)
		self.assertTrue(get_interviewers(interview.interview_type))

		frappe.set_user(NOBODY)
		self.assertRaises(frappe.PermissionError, get_feedback, interview.name)
		self.assertRaises(frappe.PermissionError, get_skill_wise_average_rating, interview.name)
		self.assertRaises(frappe.PermissionError, get_interviewers, interview.interview_type)
		self.assertRaises(frappe.PermissionError, get_expected_skill_set, interview.interview_type)
		self.assertRaises(frappe.PermissionError, get_interviewer_list, "User", "", "name", 0, 20, {})
		# rescheduling emails the interviewers: refused before anything is sent
		self.assertRaises(
			frappe.PermissionError,
			interview.reschedule_interview,
			add_days(getdate(), 3),
			"10:00:00",
			"11:00:00",
		)
