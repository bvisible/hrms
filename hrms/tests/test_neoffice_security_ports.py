# //// Neoffice — added file (no upstream equivalent)
# Rights on the whitelisted surfaces that upstream fixed on `develop` and its v16 line only (see
# NEOFFICE_FORK_MARKERS.md, « Security ports »): the companies of the site, the interview methods, who may file an
# expense claim, and the documents of an employee.

import json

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

# the module runs alone too: these records are made first (frappe reads this name)
test_dependencies = ["Company", "Employee"]

NOBODY = "umrg-nobody@example.com"
WEBSITE_USER = "umrg-website@example.com"
PORTAL_USER = "umrg-portal@example.com"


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

		# a reader with the right gets the data
		self.assertIsInstance(get_feedback(interview.name), list)
		self.assertIsInstance(get_skill_wise_average_rating(interview.name), list)
		self.assertTrue(get_interviewers(interview.interview_round))

		frappe.set_user(NOBODY)
		self.assertRaises(frappe.PermissionError, get_feedback, interview.name)
		self.assertRaises(frappe.PermissionError, get_skill_wise_average_rating, interview.name)
		self.assertRaises(frappe.PermissionError, get_interviewers, interview.interview_round)
		self.assertRaises(frappe.PermissionError, get_expected_skill_set, interview.interview_round)
		self.assertRaises(frappe.PermissionError, get_interviewer_list, "User", "", "name", 0, 20, {})
		# rescheduling emails the interviewers: refused before anything is sent
		self.assertRaises(
			frappe.PermissionError,
			interview.reschedule_interview,
			add_days(getdate(), 3),
			"10:00:00",
			"11:00:00",
		)

	def test_a_portal_account_gets_nothing_about_the_staff(self):
		employee = make_employee("umrg-staff@example.com", company="_Test Company")
		company = {"company": "_Test Company"}
		slip = stub("Salary Slip", employee=employee, net_pay=4321, **company)
		interviews = json.dumps([{"name": stub("Exit Interview", employee=employee, **company)}])
		cycle = stub("Appraisal Cycle", **company)
		schedule = stub("Shift Schedule Assignment", employee=employee, **company)
		onboarding = stub("Employee Onboarding", employee=employee, **company)
		interview, applicant = stub("Interview"), stub("Job Applicant")
		training, vehicle_log = stub("Training Event", **company), stub("Vehicle Log", employee=employee)
		timesheet = stub("Timesheet", employee=employee, **company)
		advance = stub("Employee Advance", employee=employee, advance_amount=888, currency="INR", **company)
		stub("Appraisal", employee=employee, appraisal_cycle=cycle, **company)
		gratuity = stub("Gratuity", employee=employee, amount=999, **company)
		payment = "hrms.overrides.employee_payment_entry"
		benefits = "hrms.payroll.doctype.employee_benefit_application.employee_benefit_application"
		staffing = "hrms.hr.doctype.staffing_plan.staffing_plan"
		statement = "hrms.hr.doctype.full_and_final_statement.full_and_final_statement"
		payroll = "hrms.payroll.doctype"
		closed = [
			(f"{statement}.get_account_and_amount", ("Salary Slip", slip, "_Test Company")),
			(f"{payroll}.salary_slip.salary_slip.enqueue_email_salary_slips", (json.dumps([slip]),)),
			(f"{payroll}.salary_slip.salary_slip.make_salary_slip_from_timesheet", (timesheet,)),
			(
				f"{payroll}.salary_structure_assignment.salary_structure_assignment.get_employee_currency",
				(employee,),
			),
			(f"{payroll}.salary_withholding.salary_withholding.get_payroll_frequency", (employee, getdate())),
			("hrms.api.get_company_cost_center_and_expense_account", ("_Test Company",)),
			("hrms.api.roster.get_schedule_from_assignment", (schedule,)),
			(
				"hrms.controllers.employee_boarding_controller.get_onboarding_details",
				(onboarding, "Employee Onboarding"),
			),
			("hrms.hr.doctype.appraisal_cycle.appraisal_cycle.get_appraisal_cycle_summary", (cycle,)),
			("hrms.hr.doctype.exit_interview.exit_interview.send_exit_questionnaire", (interviews,)),
			(
				"hrms.hr.doctype.expense_claim.expense_claim.get_expense_claim_account_and_cost_center",
				("Travel", "_Test Company"),
			),
			(
				"hrms.hr.doctype.interview_feedback.interview_feedback.get_applicable_interviewers",
				(interview,),
			),
			("hrms.hr.doctype.job_applicant.job_applicant.get_interview_details", (applicant,)),
			("hrms.hr.doctype.training_result.training_result.get_employees", (training,)),
			("hrms.hr.doctype.vehicle_log.vehicle_log.make_expense_claim", (vehicle_log,)),
			(
				"hrms.hr.page.organizational_chart.organizational_chart.get_children",
				("_Test Company", "_Test Company"),
			),
			(f"{payment}.get_reference_details_for_employee", ("Gratuity", gratuity, "INR")),
			(f"{payment}.get_payment_reference_details", ("Gratuity", gratuity, "INR")),
			(f"{staffing}.get_designation_counts", ("Accountant", "_Test Company")),
			(f"{staffing}.get_active_staffing_plan_details", ("_Test Company", "Accountant")),
			(
				"hrms.hr.doctype.appraisal.appraisal.get_kras_for_employee",
				("Appraisal KRA", "", "name", 0, 20, {"appraisal_cycle": cycle, "employee": employee}),
			),
			(
				"hrms.hr.doctype.expense_claim.expense_claim.get_expense_claim",
				(employee, "_Test Company", advance, getdate(), 888, 0, 0),
			),
			("hrms.api.get_advance_account", ("_Test Company",)),
			(f"{benefits}.get_max_benefits", (employee, getdate())),
			(f"{benefits}.get_max_benefits_remaining", (employee, getdate(), "none")),
			(f"{benefits}.get_earning_components_max_benefits", (employee, getdate(), "none")),
			(
				f"{benefits}.get_earning_components",
				("Salary Component", "", "name", 0, 20, {"employee": employee, "date": getdate()}),
			),
			(
				"hrms.payroll.doctype.payroll_entry.payroll_entry.get_payroll_entries_for_jv",
				("Payroll Entry", "", "name", 0, 20, {}),
			),
			("hrms.hr.page.team_updates.team_updates.get_data", ()),
		]
		not_refused = []
		with self.set_user(portal_account()):
			for method, args in closed:
				try:
					frappe.get_attr(method)(*args)
					not_refused.append(method)
				except frappe.PermissionError:
					pass
				except Exception as error:
					# any other error: the right was not the first thing asked
					not_refused.append(f"{method} ({type(error).__name__})")
		self.assertEqual(not_refused, [])

	def test_the_approvers_need_a_right(self):
		from hrms.hr.doctype.department_approver.department_approver import get_approvers

		employee = make_employee("umrg-staff@example.com", company="_Test Company")
		department = stub("Department", department_name="umrg other", company="_Test Company", lft=0, rgt=0)
		filters = {"employee": employee, "department": department, "doctype": "Leave Application"}
		with self.set_user(portal_account()):
			self.assertRaises(frappe.PermissionError, get_approvers, "User", "", "name", 0, 20, filters)
			# the employee's own department, with an approver to read
			frappe.db.set_value("Employee", employee, "leave_approver", "Administrator")
			del filters["department"]
			self.assertRaises(frappe.PermissionError, get_approvers, "User", "", "name", 0, 20, filters)
		with self.set_user("umrg-staff@example.com"):
			names = [row[0] for row in get_approvers("User", "", "name", 0, 20, filters)]
			self.assertIn("Administrator", names)

	def test_the_people_who_need_these_methods_keep_them(self):
		from hrms.hr.doctype.expense_claim.expense_claim import get_expense_claim_account_and_cost_center
		from hrms.hr.doctype.full_and_final_statement.full_and_final_statement import get_account_and_amount
		from hrms.hr.page.organizational_chart.organizational_chart import get_children
		from hrms.overrides.employee_payment_entry import get_payment_reference_details
		from hrms.payroll.doctype.employee_benefit_application.employee_benefit_application import (
			get_max_benefits,
		)

		employee = make_employee("umrg-staff@example.com", company="_Test Company")
		slip = stub("Salary Slip", employee=employee, net_pay=4321, company="_Test Company")
		money = {"employee": employee, "company": "_Test Company", "currency": "INR"}
		advance = stub("Employee Advance", advance_amount=900, paid_amount=888, exchange_rate=1, **money)
		encashment = stub("Leave Encashment", encashment_amount=555, posting_date=getdate(), **money)
		create_user("umrg-claim-hr@example.com", "HR User")
		create_user("umrg-pays@example.com", "Accounts User")
		account = {"company": "_Test Company", "default_account": "Travel Expenses - _TC"}
		claim_type = frappe.get_doc(
			{"doctype": "Expense Claim Type", "expense_type": "umrg trips", "accounts": [account]}
		).insert(ignore_if_duplicate=True)
		with self.set_user("umrg-claim-hr@example.com"):
			self.assertEqual(get_account_and_amount("Salary Slip", slip, "_Test Company")[1], 4321)
			# HR writes the final statement of a person whose advance only the accountants read
			self.assertEqual(get_account_and_amount("Employee Advance", advance, "_Test Company")[1], 888)
			answer = get_expense_claim_account_and_cost_center(claim_type.name, "_Test Company")
			self.assertEqual(answer["account"], "Travel Expenses - _TC")
			self.assertTrue(get_children("_Test Company", "_Test Company"))
		# an accountant pays a leave encashment without reading it
		with self.set_user("umrg-pays@example.com"):
			self.assertFalse(frappe.has_permission("Leave Encashment", "read", encashment))
			details = get_payment_reference_details("Leave Encashment", encashment, "INR")
			self.assertEqual(details.outstanding_amount, 555)
		# the employee's own claim form asks for the account of its type, and the chart shows the page's roles
		with self.set_user("umrg-staff@example.com"):
			answer = get_expense_claim_account_and_cost_center(claim_type.name, "_Test Company")
			self.assertEqual(answer["account"], "Travel Expenses - _TC")
			self.assertEqual(get_max_benefits(employee, getdate()), 0)
			self.assertTrue(get_children("_Test Company", "_Test Company"))


def portal_account():
	"""A customer of the portal: a website user with the Customer role, no role of the desk."""
	if not frappe.db.exists("User", PORTAL_USER):
		user = frappe.new_doc("User")
		user.update({"email": PORTAL_USER, "first_name": "umrg", "user_type": "Website User"})
		user.append("roles", {"role": "Customer"})
		user.flags.no_welcome_mail = True
		user.insert(ignore_permissions=True)
	return PORTAL_USER


def stub(doctype, **fields):
	"""A bare row: only the right is judged here, the document only has to exist."""
	doc = frappe.new_doc(doctype)
	doc.update(fields)
	doc.name = f"umrg-{frappe.generate_hash(length=10)}"
	doc.db_insert()
	return doc.name
