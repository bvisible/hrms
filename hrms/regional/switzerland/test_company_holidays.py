# //// Neoffice — added file (no upstream equivalent): tests of the page's public holidays (company_holidays.py).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import datetime
import json

import frappe
from frappe.tests.classes.context_managers import freeze_time
from frappe.tests.roles import as_role
from frappe.utils import getdate

from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days
from hrms.regional.switzerland import company_holidays
from hrms.regional.switzerland.test_public_holidays import (
	CORPUS_CHRISTI,
	EASTER_MONDAY,
	PROVIDER_2027,
	SAINT_JOSEPH,
	HolidaysCase,
	provider,
)
from hrms.utils.holiday_list import get_holiday_list_for_employee

TODAY = "2027-02-01"
OUTING = {"date": "2027-06-14", "name": "Sortie d'entreprise"}
# The days a workshop of Geneva closes besides the canton's: two bridges and three days off around the holidays
BRIDGES = [
	{"date": "2027-05-07", "name": "Pont de l'Ascension"},
	{"date": "2027-09-10", "name": "Pont du Jeûne genevois"},
	{"date": "2027-12-28", "name": "Fermeture de fin d'année"},
	{"date": "2027-12-29", "name": "Fermeture de fin d'année"},
	{"date": "2027-12-30", "name": "Fermeture de fin d'année"},
]


class CompanyHolidaysCase(HolidaysCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(frappe.set_user, "Administrator")
		# One day for everything, HRMS' own reading of the assignments included
		self.enterContext(freeze_time(f"{TODAY} 12:00:00"))
		self.company = frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": "_Test Holidays Of A Canton",
				"abbr": "_THC",
				"default_currency": "CHF",
				"country": "Switzerland",
			}
		)
		self.company.flags.ignore_mandatory = True
		self.company.insert(ignore_permissions=True)
		self.company = self.company.name
		self.people = [self.an_employee(name) for name in ("Anna", "Bruno")]
		self.hr = self.an_account("hr", "HR Manager")
		self.enterContext(provider(PROVIDER_2027))
		self.forget_the_provider()
		self.addCleanup(self.forget_the_provider)

	def forget_the_provider(self):
		for year in (2027, 2028):
			frappe.cache.delete_value(f"ch_open_holidays|{year}|FR")

	def an_account(self, name, *roles):
		email = f"company-holidays-{name}@example.com"
		if not frappe.db.exists("User", email):
			frappe.get_doc(
				{"doctype": "User", "email": email, "first_name": name.title(), "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		frappe.get_doc("User", email).add_roles(*roles)
		return email

	def an_employee(self, name):
		doc = frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": f"_THC {name}",
				"gender": frappe.get_all("Gender", pluck="name", limit=1)[0],
				"date_of_birth": "1990-01-01",
				"date_of_joining": "2020-01-01",
				"company": self.company,
				"status": "Active",
			}
		)
		doc.flags.ignore_mandatory = True
		return doc.insert(ignore_permissions=True).name

	def save(self, canton="VS", role=None, **values):
		for key in ("choices", "own_days", "weekly", "people"):
			if key in values:
				values[key] = json.dumps(values[key])
		with as_role(role or self.hr):
			return company_holidays.save(self.company, canton, year=2027, **values)

	def closed(self, employee):
		doc = frappe.get_doc("Holiday List", get_holiday_list_for_employee(employee))
		return {getdate(row.holiday_date) for row in doc.holidays if not row.weekly_off}


class TestTheCompany(CompanyHolidaysCase):
	def test_a_canton_chosen_closes_its_days_for_everybody_this_year_and_the_next(self):
		self.save("VS", choices={"legal_off": ["Fête-Dieu"], "local_on": ["Lundi de Pâques"]})
		closed = self.closed(self.people[0])
		self.assertTrue({SAINT_JOSEPH, EASTER_MONDAY} <= closed)
		self.assertNotIn(CORPUS_CHRISTI, closed)
		self.assertEqual(closed, self.closed(self.people[1]))
		doc = frappe.get_doc("Holiday List", company_holidays.company_list(self.company))
		self.assertEqual(getdate(doc.to_date), datetime.date(2028, 12, 31))

	def test_the_page_reads_what_was_saved(self):
		said = self.save(
			"VS", choices={"legal_off": ["Fête-Dieu"], "local_on": ["Lundi de Pâques"]}, own_days=[OUTING]
		)
		usual = said["lists"][0]
		days = {day["date"]: (day["kind"], day["on"]) for day in usual["days"]}
		self.assertEqual((usual["canton"], usual["weekly"], usual["people"]), ("VS", [5, 6], []))
		self.assertEqual(days[str(SAINT_JOSEPH)], ("legal", 1))
		self.assertEqual(days[str(CORPUS_CHRISTI)], ("legal", 0))
		self.assertEqual(days[str(EASTER_MONDAY)], ("local", 1))
		self.assertEqual(days[OUTING["date"]], ("own", 1))
		self.assertEqual(said["years"], [2027, 2028])

	def test_a_day_of_the_company_taken_off_the_page_leaves_the_list(self):
		self.save("VS", own_days=[OUTING])
		self.assertIn(getdate(OUTING["date"]), self.closed(self.people[0]))
		self.save("VS", own_days=[])
		self.assertNotIn(getdate(OUTING["date"]), self.closed(self.people[0]))

	def test_geneva_has_its_own_days_and_the_bridges_the_company_adds(self):
		said = self.save("GE", own_days=BRIDGES)
		days = {day["date"]: (day["kind"], day["on"]) for day in said["lists"][0]["days"]}
		self.assertEqual(
			{day for day, (kind, _on) in days.items() if kind == "legal"},
			{
				"2027-01-01",
				"2027-03-26",
				"2027-03-29",
				"2027-05-06",
				"2027-05-17",
				"2027-08-01",
				"2027-09-09",  # Jeûne genevois
				"2027-12-25",
				"2027-12-31",  # Restauration de la République
			},
		)
		self.assertEqual([day["date"] for day in BRIDGES if days.get(day["date"]) != ("own", 1)], [])
		# the canton's days come back the year after, a bridge is chosen each year
		next_year = {day for day in self.closed(self.people[0]) if day.year == 2028}
		self.assertIn(datetime.date(2028, 9, 7), next_year)
		self.assertFalse(next_year & {getdate(day["date"]).replace(year=2028) for day in BRIDGES})

	def test_a_day_the_company_closes_is_not_taken_from_the_vacations(self):
		self.save("GE", own_days=BRIDGES)
		leave_type = frappe.get_doc(
			{"doctype": "Leave Type", "leave_type_name": "_Test Vacations Of A Canton", "include_holiday": 0}
		).insert(ignore_permissions=True)
		monday, sunday = getdate("2027-05-03"), getdate("2027-05-09")
		week = get_number_of_leave_days(self.people[0], leave_type.name, monday, sunday)
		self.assertEqual(week, 3)  # Monday to Wednesday: Ascension, its bridge and the weekend are closed

	def test_the_days_of_another_canton_are_shown_before_they_are_saved(self):
		self.save("VS", own_days=[OUTING])
		with as_role(self.hr):
			shown = company_holidays.preview(
				self.company, "GE", 2027, company_holidays.company_list(self.company)
			)
		days = {day["date"]: day["kind"] for day in shown["days"]}
		self.assertNotIn(str(SAINT_JOSEPH), days)
		self.assertEqual((days[str(EASTER_MONDAY)], days[OUTING["date"]]), ("legal", "own"))
		self.assertIn(SAINT_JOSEPH, self.closed(self.people[0]))

	def test_a_list_another_company_follows_is_left_to_it(self):
		self.save("VS")
		shared = company_holidays.company_list(self.company)
		other = frappe.db.get_value("Company", {"name": ["!=", self.company]}, "name")
		frappe.db.set_value("Company", other, "default_holiday_list", shared)
		self.save("GE")
		self.assertNotEqual(company_holidays.company_list(self.company), shared)
		self.assertEqual(frappe.db.get_value("Holiday List", shared, "subdivision"), "VS")

	def test_a_wrong_canton_or_a_day_of_another_year_is_refused(self):
		for wrong in ({"canton": "XX"}, {"own_days": [{"date": "2029-01-02", "name": "x"}]}):
			with self.subTest(wrong=wrong), self.assertRaises(frappe.ValidationError):
				self.save(**wrong)


class TestThePeopleOfAnotherCanton(CompanyHolidaysCase):
	def test_they_follow_it_from_today_and_the_company_again_when_asked(self):
		anna, bruno = self.people
		self.save("VS")
		said = self.save("GE", people=[anna])
		self.assertNotIn(SAINT_JOSEPH, self.closed(anna))
		self.assertIn(SAINT_JOSEPH, self.closed(bruno))
		other = said["lists"][1]
		self.assertEqual((other["canton"], [one["name"] for one in other["people"]]), ("GE", [anna]))
		# the company's own choice does not take them back
		self.save("VS", choices={"legal_off": ["Fête-Dieu"]})
		self.assertNotIn(SAINT_JOSEPH, self.closed(anna))
		with as_role(self.hr):
			said = company_holidays.back_to_usual(self.company, other["name"])
		self.assertEqual(len(said["lists"]), 1)
		self.assertIn(SAINT_JOSEPH, self.closed(anna))

	def test_one_taken_off_the_list_follows_the_company_again(self):
		anna, bruno = self.people
		self.save("VS")
		name = self.save("GE", people=[anna, bruno])["lists"][1]["name"]
		self.save("GE", people=[bruno], holiday_list=name)
		self.assertIn(SAINT_JOSEPH, self.closed(anna))
		self.assertNotIn(SAINT_JOSEPH, self.closed(bruno))

	def test_nobody_or_somebody_of_another_company_is_refused(self):
		self.save("VS")
		for people in ([], ["HR-EMP-OF-NOBODY"]):
			with self.subTest(people=people), self.assertRaises(frappe.ValidationError):
				self.save("GE", people=people)


class TestWhoMay(CompanyHolidaysCase):
	def test_a_portal_account_and_an_employee_neither_read_nor_write(self):
		for role in ("portal_customer", self.an_account("employee", "Employee", "Employee Self Service")):
			with self.subTest(role=role):
				with self.assertRaises(frappe.PermissionError):
					self.save("VS", role=role)
				with as_role(role), self.assertRaises(frappe.PermissionError):
					company_holidays.read(self.company)
