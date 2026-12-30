# //// Neoffice — added file (no upstream equivalent): the company's own hours, from its choices to the balance and the pay
# //// (asked on 30.12.2026).
"""A company chooses its rates; its people are counted by their schedule.

The HR manager saves the choices: the least of the law is proposed, each rate is a figure they change, a Saturday is a line they add. The
people without an agreement are counted, somebody under a collective agreement is not touched, the director is left out, a new employee
follows. A week is kept from the check-ins; its hours over wait until somebody accepts them, then they are in the balance; paid, they are
in the lines of the pay with their rate. A public holiday earns its supplement, a day the company closes does not.
"""

import datetime
from unittest.mock import patch

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, getdate

from hrms.hr.working_time import company as house
from hrms.hr.working_time import rules, schedule, setup
from hrms.hr.working_time.agreement import EMPLOYEE_FIELD
from hrms.hr.working_time.payable import payable_lines
from hrms.hr.working_time.statement import establish_statement
from hrms.hr.working_time.store import approve_week, balance_of, record_week

COMPANY = "_Test Hours House"
PLAN = schedule.Plan(periods=((8.0, 12.0), (13.0, 17.0)), late=60)


def last_monday(weeks=2):
	today = getdate()
	return today - datetime.timedelta(days=today.weekday() + 7 * weeks)


def five_days(employee, days):
	return {getdate(day): PLAN for day in days if getdate(day).weekday() < 5}


class TestTheHoursOfACompany(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		for name in (
			"labour_agreement_rule",
			"labour_agreement",
			"working_time_week",
			"working_time_statement",
		):
			frappe.reload_doc("hr", "doctype", name)
		setup.after_migrate()
		if not frappe.get_meta("Holiday").has_field("ch_company_day"):
			from hrms.regional.switzerland.setup import make_custom_fields

			make_custom_fields()
		if not frappe.db.exists("Company", COMPANY):
			frappe.get_doc(
				{
					"doctype": "Company",
					"company_name": COMPANY,
					"abbr": "THH",
					"default_currency": "CHF",
					"country": "Switzerland",
				}
			).insert(ignore_permissions=True)

	def setUp(self):
		frappe.set_user("Administrator")
		plans = patch.object(schedule, "plans_of", five_days)
		plans.start()
		self.addCleanup(plans.stop)
		later = patch.object(house.frappe, "enqueue")
		self.later = later.start()
		self.addCleanup(later.stop)
		self.monday = last_monday()
		frappe.db.savepoint("a_test_of_the_hours")
		self.addCleanup(self.as_before)
		self.hr = self.an_account("hr", "HR Manager")

	def as_before(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="a_test_of_the_hours")
		frappe.clear_cache()

	def an_account(self, name, role):
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": f"essais+hours-{name}-{frappe.generate_hash(length=8)}@neoemail.ch",
				"first_name": name.title(),
				"send_welcome_email": 0,
				"roles": [{"role": role}],
			}
		)
		return user.insert(ignore_permissions=True).name

	def employee(self, first_name="Ada", **more):
		"""A name of their own: a site may name its employees by their name."""
		return (
			frappe.get_doc(
				{
					"doctype": "Employee",
					"first_name": first_name,
					"last_name": f"Of The Hours {frappe.generate_hash(length=8)}",
					"company": COMPANY,
					"gender": "Female",
					"date_of_birth": "1990-05-08",
					"date_of_joining": "2024-01-01",
					"status": "Active",
					**more,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def choose(self, **more):
		with as_role(self.hr):
			return house.save(COMPANY, {**house.proposed(), "on": 1, "since": str(self.monday), **more})

	def clock(self, employee, day, *times):
		for number, time in enumerate(times):
			frappe.get_doc(
				{
					"doctype": "Employee Checkin",
					"employee": employee,
					"time": f"{day} {time}:00",
					"log_type": "OUT" if number % 2 else "IN",
					"latitude": 46.2,
					"longitude": 6.1,
				}
			).insert(ignore_permissions=True)

	def a_week(self, employee, wednesday=("08:00", "12:00", "13:00", "19:30")):
		for offset in range(5):
			times = wednesday if offset == 2 else ("08:00", "12:00", "13:00", "17:00")
			self.clock(employee, add_days(self.monday, offset), *times)
		return record_week(employee, self.monday)

	def test_the_least_of_the_law_is_proposed_and_every_rate_is_changed(self):
		with as_role(self.hr):
			shown = house.read(COMPANY)
		self.assertEqual(shown["on"], 0)
		self.assertEqual(shown["overtime_percent"], 25)
		self.assertEqual(
			{one["kind"]: one["percent"] for one in shown["rates"]},
			{"sunday": 50, "public_holiday": 50, "night": 25},
		)
		self.assertEqual(shown["law"]["overtime"]["article"], "CO art. 321c al. 3")
		saturday = {
			"kind": "other",
			"label": "Saturday",
			"weekdays": [6],
			"from": "12:00",
			"to": "23:00",
			"percent": 30,
		}
		kept = self.choose(
			overtime_percent=30, rates=[{"kind": "sunday", "label": "Sunday", "percent": 100}, saturday]
		)
		self.assertEqual((kept["on"], kept["overtime_percent"]), (1, 30))
		self.assertEqual(
			[(one["kind"], one["label"], one["percent"], one["from"], one["to"]) for one in kept["rates"]],
			[("sunday", "Sunday", 100, "23:00", "23:00"), ("other", "Saturday", 30, "12:00", "23:00")],
		)

	def test_a_line_that_did_not_change_keeps_who_confirmed_it(self):
		name = self.choose()["agreement"]
		first = {row.rule: row.name for row in frappe.get_doc("Labour Agreement", name).rules}
		self.choose(overtime_percent=40)
		after = frappe.get_doc("Labour Agreement", name)
		changed = [row.rule for row in after.rules if first.get(row.rule) != row.name]
		self.assertEqual(changed, ["overtime_supplement_percent"])
		self.assertTrue(all(row.state == "Confirmed" and row.confirmed_by for row in after.rules))

	def test_a_rate_out_of_reason_and_a_line_without_hours_are_refused(self):
		for wrong in (
			{"overtime_percent": 900},
			{"rates": [{"kind": "night", "label": "Night", "percent": 25, "from": "23:00", "to": "23:00"}]},
			{"rates": [{"kind": "other", "label": "", "percent": 25, "from": "20:00", "to": "23:00"}]},
		):
			with self.assertRaises(frappe.ValidationError):
				self.choose(**wrong)

	def test_who_is_counted(self):
		held = frappe.get_doc(
			{
				"doctype": "Labour Agreement",
				"agreement_name": "_Test trade agreement",
				"kind": "Collective agreement",
				"rules": [],
			}
		).insert(ignore_permissions=True)
		here, trade = self.employee("Ada"), self.employee("Tom", **{EMPLOYEE_FIELD: held.name})
		kept = self.choose()
		self.assertEqual(frappe.db.get_value("Employee", here, EMPLOYEE_FIELD), kept["agreement"])
		self.assertEqual(frappe.db.get_value("Employee", trade, EMPLOYEE_FIELD), held.name)
		self.assertEqual([one["employee"] for one in kept["people"]["others"]], [trade])
		self.assertEqual(
			frappe.db.get_value("Employee", self.employee("Eve"), EMPLOYEE_FIELD), kept["agreement"]
		)
		with as_role(self.hr):
			self.assertFalse(house.count_employee(here, 0)["counted"])
		self.choose(overtime_percent=30)
		self.assertFalse(
			frappe.db.get_value("Employee", here, EMPLOYEE_FIELD), "left out, they stay left out"
		)
		with as_role(self.hr):
			self.assertTrue(house.count_employee(here, 1)["counted"])

	def test_a_week_waits_then_enters_the_balance(self):
		employee = self.employee()
		self.choose()
		week = frappe.get_doc("Working Time Week", self.a_week(employee))
		self.assertEqual(
			(week.due, week.done, week.flex, week.over, week.needs_approval), (40, 42.5, 1, 1.5, 1)
		)
		self.assertEqual(house.of_employee(employee)["account"]["waiting"], 1.5)
		self.assertEqual([row.name for row in house.waiting(COMPANY)], [week.name])
		before = balance_of(employee)
		self.assertEqual((before.flex, before.over_left), (1, 0))
		with as_role(self.hr):
			approve_week(week.name)
		after = balance_of(employee)
		self.assertEqual((after.flex, after.over_left, after.total), (1, 1.5, 2.5))
		self.assertEqual(house.waiting(COMPANY), [])
		record_week(employee, self.monday)
		self.assertTrue(
			frappe.db.get_value("Working Time Week", week.name, "approved_by"), "the same hours stay accepted"
		)

	def test_paid_the_hours_over_reach_the_pay_with_their_rate(self):
		employee = self.employee()
		self.choose(overtime=rules.PAID, overtime_percent=30, approval=0)
		self.a_week(employee)
		first = self.monday.replace(day=1)
		last = getdate(frappe.utils.get_last_day(add_days(self.monday, 6)))
		with patch("hrms.hr.working_time.schedule.hourly_divisor", return_value=173.33):
			found = payable_lines(employee, first, last)
		self.assertEqual(found["hourly_divisor"], 173.33)
		if last <= getdate():
			self.assertEqual(
				[(one["kind"], one["hours"], one["supplement_percent"]) for one in found["lines"]],
				[("overtime", 1.5, 30)],
			)

	def test_a_statement_adds_the_leeway_and_the_hours_over(self):
		employee = self.employee()
		self.choose(approval=0)
		self.a_week(employee)
		statement = frappe.get_doc("Working Time Statement", establish_statement(employee, self.monday))
		week = next(one for one in frappe.parse_json(statement.weeks) if one["monday"] == str(self.monday))
		self.assertEqual(week["net"], 2.5)

	def test_a_public_holiday_earns_its_supplement_and_a_closing_day_does_not(self):
		employee = self.employee()
		self.choose(approval=0)
		listed = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": f"_Test hours {frappe.generate_hash(length=6)}",
				"from_date": add_days(self.monday, -30),
				"to_date": add_days(self.monday, 60),
				"holidays": [
					{"holiday_date": add_days(self.monday, 1), "description": "Feast"},
					{"holiday_date": add_days(self.monday, 3), "description": "Bridge", "ch_company_day": 1},
				],
			}
		).insert(ignore_permissions=True)
		ranges = [
			{"holiday_list": listed.name, "from_date": self.monday, "to_date": add_days(self.monday, 8)}
		]
		for offset in (0, 1, 2, 3, 4):
			self.clock(employee, add_days(self.monday, offset), "08:00", "12:00", "13:00", "17:00")
		with patch("hrms.utils.holiday_list.get_holiday_list_ranges_for_employee", return_value=ranges):
			week = frappe.get_doc("Working Time Week", record_week(employee, self.monday))
			lines = payable_lines(employee, self.monday, add_days(self.monday, 6))["lines"]
		days = frappe.parse_json(week.days)
		self.assertEqual(week.over, 16, "both days are over: neither was due")
		self.assertEqual(
			[days[1]["over_lines"], days[3]["over_lines"]],
			[[{"hours": 8, "percent": 0}], [{"hours": 8, "percent": 25}]],
		)
		ranges = [
			(one["label"], one["hours"], one["supplement_percent"])
			for one in lines
			if one["kind"] == "time_range"
		]
		self.assertEqual(ranges, [("Public holiday", 8, 50)])

	def test_switched_off_nobody_is_counted_and_what_was_counted_stays(self):
		employee = self.employee()
		name = self.choose()["agreement"]
		self.a_week(employee)
		with as_role(self.hr):
			self.assertEqual(house.save(COMPANY, {"on": 0})["on"], 0)
		self.assertFalse(frappe.db.get_value("Employee", employee, EMPLOYEE_FIELD))
		self.assertTrue(frappe.db.exists("Labour Agreement", name))

	def test_an_employee_reads_their_own_account_and_changes_nothing(self):
		employee, other = self.employee(), self.employee("Bea")
		self.choose()
		own = self.an_account("own", "Employee")
		frappe.db.set_value("Employee", employee, "user_id", own)
		# ERPNext takes the role back from an account no employee has
		frappe.get_doc("User", own).add_roles("Employee")
		frappe.set_user(own)
		self.assertFalse(house.of_employee(employee)["may_change"])
		for refused in (
			lambda: house.of_employee(other),
			lambda: house.read(COMPANY),
			lambda: house.save(COMPANY, {"on": 0}),
			lambda: house.count_employee(employee, 0),
		):
			with self.assertRaises(frappe.PermissionError):
				refused()
