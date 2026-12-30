# //// Neoffice — added file (no upstream equivalent): tests of the page's public holidays (company_holidays.py).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import datetime
import json
from unittest.mock import patch

import frappe
from frappe.tests.classes.context_managers import freeze_time
from frappe.tests.roles import as_role
from frappe.utils import getdate

from hrms.hr.doctype.leave_application.leave_application import get_number_of_leave_days
from hrms.regional.switzerland import company_holidays, public_holidays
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
JEUNE_GENEVOIS = datetime.date(2027, 9, 9)  # legal in Geneva, a Thursday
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
		for year in (2027, 2028, 2029):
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
		for key in ("choices", "own_days", "weekly"):
			if key in values:
				values[key] = json.dumps(values[key])
		values.setdefault("year", 2027)
		cantons = canton if isinstance(canton, str) else json.dumps(canton)
		with as_role(role or self.hr):
			return company_holidays.save(self.company, cantons, **values)

	def choose(self, employee, *cantons, role=None):
		with as_role(role or self.hr):
			return company_holidays.choose_cantons(employee, json.dumps(cantons))

	def closed(self, employee):
		doc = frappe.get_doc("Holiday List", get_holiday_list_for_employee(employee))
		return {getdate(row.holiday_date) for row in doc.holidays if not row.weekly_off}


class TestTheCompany(CompanyHolidaysCase):
	def test_a_canton_chosen_closes_its_days_for_everybody_for_the_years_the_page_shows(self):
		self.save("VS", choices={"legal_off": ["Fête-Dieu"], "local_on": ["Lundi de Pâques"]})
		closed = self.closed(self.people[0])
		self.assertTrue({SAINT_JOSEPH, EASTER_MONDAY} <= closed)
		self.assertNotIn(CORPUS_CHRISTI, closed)
		self.assertEqual(closed, self.closed(self.people[1]))
		doc = frappe.get_doc("Holiday List", company_holidays.company_list(self.company))
		self.assertEqual(getdate(doc.to_date), datetime.date(2029, 12, 31))

	def test_the_page_reads_what_was_saved(self):
		said = self.save(
			"VS", choices={"legal_off": ["Fête-Dieu"], "local_on": ["Lundi de Pâques"]}, own_days=[OUTING]
		)
		usual = said["list"]
		days = {day["date"]: (day["kind"], day["on"]) for day in usual["days"]}
		self.assertEqual((usual["cantons"], usual["weekly"], said["people"]), (["VS"], [5, 6], []))
		self.assertEqual(days[str(SAINT_JOSEPH)], ("legal", 1))
		self.assertEqual(days[str(CORPUS_CHRISTI)], ("legal", 0))
		self.assertEqual(days[str(EASTER_MONDAY)], ("local", 1))
		self.assertEqual(days[OUTING["date"]], ("own", 1))
		self.assertEqual(said["years"], [2027, 2028, 2029])

	def test_a_day_of_the_company_taken_off_the_page_leaves_the_list(self):
		self.save("VS", own_days=[OUTING])
		self.assertIn(getdate(OUTING["date"]), self.closed(self.people[0]))
		self.save("VS", own_days=[])
		self.assertNotIn(getdate(OUTING["date"]), self.closed(self.people[0]))

	def test_geneva_has_its_own_days_and_the_bridges_the_company_adds(self):
		said = self.save("GE", own_days=BRIDGES)
		days = {day["date"]: (day["kind"], day["on"]) for day in said["list"]["days"]}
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
				self.company, "GE", 2027, json.dumps({"legal_off": ["Ascension"]})
			)
		days = {day["date"]: (day["kind"], day["on"]) for day in shown["days"]}
		self.assertNotIn(str(SAINT_JOSEPH), days)
		self.assertEqual((days[str(EASTER_MONDAY)], days["2027-05-06"]), (("legal", 1), ("legal", 0)))
		self.assertIn(SAINT_JOSEPH, self.closed(self.people[0]))

	def test_a_canton_replaced_takes_its_days_away_and_leaves_the_companys(self):
		self.save("VS", choices={"local_on": ["Lundi de Pâques"]}, own_days=[OUTING])
		self.save("GE", own_days=[OUTING])
		closed = self.closed(self.people[0])
		self.assertNotIn(SAINT_JOSEPH, closed)
		self.assertTrue({EASTER_MONDAY, getdate(OUTING["date"])} <= closed)

	def test_the_days_the_company_added_are_offered_again_the_year_after_beside_their_public_holiday(self):
		self.save("GE", own_days=[*BRIDGES, OUTING])
		with as_role(self.hr):
			said = company_holidays.read(self.company, 2028)["list"]
		self.assertEqual([day for day in said["days"] if day["kind"] == "own"], [])
		self.assertEqual(
			{day["date"]: day["name"] for day in said["last_year"]},
			{
				"2028-05-26": "Pont de l'Ascension",  # Ascension is the 25th of May, a Thursday
				"2028-06-14": "Sortie d'entreprise",
				"2028-09-08": "Pont du Jeûne genevois",
				"2028-12-28": "Fermeture de fin d'année",
				"2028-12-29": "Fermeture de fin d'année",  # the 30th is a Saturday
			},
		)

	def test_a_choice_about_a_day_this_year_does_not_have_is_kept(self):
		self.save("NE", year=2027, choices={"legal_off": ["Le jour d'après de Nouvel An"]})
		self.save("NE", year=2028)
		doc = frappe.get_doc("Holiday List", company_holidays.company_list(self.company))
		self.assertEqual(
			json.loads(doc.get(public_holidays.CHOICES))["legal_off"], ["Le jour d'après de Nouvel An"]
		)

	def test_the_third_year_is_written_too_with_its_own_days(self):
		bridge = {"date": "2029-05-11", "name": "Pont de l'Ascension"}
		self.save("GE", own_days=[OUTING])
		self.save("GE", own_days=[bridge], year=2029)
		closed = self.closed(self.people[0])
		self.assertTrue(
			{getdate(OUTING["date"]), getdate(bridge["date"]), datetime.date(2029, 5, 10)} <= closed
		)

	def test_a_list_another_company_follows_is_left_to_it(self):
		self.save("VS")
		shared = company_holidays.company_list(self.company)
		other = frappe.db.get_value("Company", {"name": ["!=", self.company]}, "name")
		frappe.db.set_value("Company", other, "default_holiday_list", shared)
		self.save("GE")
		self.assertNotEqual(company_holidays.company_list(self.company), shared)
		self.assertEqual(frappe.db.get_value("Holiday List", shared, "subdivision"), "VS")

	def test_a_wrong_canton_or_a_day_of_another_year_is_refused(self):
		for wrong in (
			{"canton": "XX"},
			{"canton": []},
			{"canton": ["GE", "XX"]},
			{"own_days": [{"date": "2029-01-02", "name": "x"}]},
		):
			with self.subTest(wrong=wrong), self.assertRaises(frappe.ValidationError):
				self.save(**wrong)


class TestSeveralCantons(CompanyHolidaysCase):
	"""Asked on 30.12.2026: a canton is the company's and everybody's; the record of an employee says whether only some apply."""

	def test_everybody_follows_every_canton_and_a_day_they_share_is_there_once(self):
		said = self.save(["VS", "GE"])
		closed = self.closed(self.people[0])
		self.assertTrue({SAINT_JOSEPH, EASTER_MONDAY, JEUNE_GENEVOIS} <= closed)
		self.assertEqual(closed, self.closed(self.people[1]))
		doc = frappe.get_doc("Holiday List", company_holidays.company_list(self.company))
		dates = [getdate(row.holiday_date) for row in doc.holidays]
		self.assertEqual(len(dates), len(set(dates)))
		days = [day for day in said["list"]["days"] if day["kind"] != "own"]
		self.assertEqual(len(days), len({day["date"] for day in days}))
		where = {day["date"]: day["cantons"] for day in days}
		self.assertEqual(where["2027-05-06"], ["VS", "GE"])
		self.assertEqual(where[str(SAINT_JOSEPH)], ["VS"])
		self.assertEqual(where[str(JEUNE_GENEVOIS)], ["GE"])
		self.assertEqual(said["list"]["cantons"], ["VS", "GE"])

	def test_a_canton_taken_off_leaves_with_its_days(self):
		self.save(["VS", "GE"])
		self.save(["GE"])
		closed = self.closed(self.people[0])
		self.assertNotIn(SAINT_JOSEPH, closed)
		self.assertIn(JEUNE_GENEVOIS, closed)

	def test_an_employee_follows_one_of_them_and_the_days_the_company_adds(self):
		anna, bruno = self.people
		self.save(["VS", "GE"], choices={"legal_off": ["Ascension"]}, own_days=[OUTING])
		said = self.choose(anna, "GE")
		self.assertEqual((said["followed"], said["may_write"]), (["GE"], True))
		closed = self.closed(anna)
		self.assertNotIn(SAINT_JOSEPH, closed)
		self.assertNotIn(datetime.date(2027, 5, 6), closed)  # Ascension, worked by the company
		self.assertTrue({JEUNE_GENEVOIS, getdate(OUTING["date"])} <= closed)
		self.assertIn(SAINT_JOSEPH, self.closed(bruno))

	def test_what_changes_for_the_company_changes_for_them(self):
		anna = self.people[0]
		self.save(["VS", "GE"], own_days=[OUTING])
		self.choose(anna, "GE")
		said = self.save(["VS", "GE"], choices={"legal_off": ["Jeûne genevois"]}, own_days=BRIDGES)
		closed = self.closed(anna)
		self.assertNotIn(JEUNE_GENEVOIS, closed)
		self.assertNotIn(getdate(OUTING["date"]), closed)
		self.assertIn(getdate(BRIDGES[0]["date"]), closed)
		self.assertEqual([(one["name"], one["cantons"]) for one in said["people"]], [(anna, ["GE"])])

	def test_the_canton_they_follow_leaves_the_company_and_they_follow_the_others(self):
		anna, bruno = self.people
		self.save(["VS", "GE", "VD"])
		self.choose(anna, "GE")
		self.choose(bruno, "GE", "VS")
		said = self.save(["VS", "VD"])
		self.assertEqual(self.followed(anna), ["VS", "VD"])
		self.assertEqual(self.followed(bruno), ["VS"])
		self.assertEqual([one["name"] for one in said["people"]], [bruno])

	def test_all_of_them_is_the_companys_list_again(self):
		anna = self.people[0]
		self.save(["VS", "GE"])
		self.choose(anna, "GE")
		self.choose(anna, "GE", "VS")
		self.assertEqual(get_holiday_list_for_employee(anna), company_holidays.company_list(self.company))

	def test_two_employees_of_the_same_canton_share_one_list(self):
		anna, bruno = self.people
		self.save(["VS", "GE"])
		self.choose(anna, "GE")
		self.choose(bruno, "GE")
		self.assertEqual(get_holiday_list_for_employee(anna), get_holiday_list_for_employee(bruno))

	def test_a_list_typed_by_hand_for_somebody_is_left_as_it_is(self):
		anna = self.people[0]
		self.save(["VS", "GE"])
		own = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": "_THC Typed by hand",
				"from_date": "2027-01-01",
				"to_date": "2027-12-31",
				"holidays": [{"holiday_date": "2027-02-15", "description": "Lundi"}],
			}
		).insert(ignore_permissions=True)
		company_holidays.follow_from_today(anna, own.name)
		self.save(["VS"])
		self.assertEqual(get_holiday_list_for_employee(anna), own.name)
		self.assertEqual(self.closed(anna), {datetime.date(2027, 2, 15)})

	def test_a_canton_the_company_does_not_have_and_none_at_all_are_refused(self):
		self.save(["VS", "GE"])
		for wrong in (["ZH"], []):
			with self.subTest(wrong=wrong), self.assertRaises(frappe.ValidationError):
				self.choose(self.people[0], *wrong)

	def test_the_record_offers_nothing_where_the_company_has_one_canton(self):
		self.save("VS")
		with as_role(self.hr):
			self.assertIsNone(company_holidays.cantons_of_employee(self.people[0], self.company))

	def test_the_next_year_is_written_for_both_lists(self):
		anna = self.people[0]
		self.save(["VS", "GE"])
		self.choose(anna, "GE")
		# the job commits each list: here it would keep the company of the test
		with (
			freeze_time("2029-02-01 12:00:00"),
			provider([]),
			patch.object(frappe.db, "commit"),
			patch.object(frappe.db, "rollback"),
		):
			public_holidays.top_up_holiday_lists()
		self.assertIn(datetime.date(2030, 5, 30), self.closed(anna))  # Ascension
		self.assertNotIn(datetime.date(2030, 3, 19), self.closed(anna))
		self.assertIn(datetime.date(2030, 3, 19), self.closed(self.people[1]))

	def followed(self, employee):
		with as_role(self.hr):
			return company_holidays.cantons_of_employee(employee, self.company)["followed"]


class TestWhoMay(CompanyHolidaysCase):
	def test_a_portal_account_and_an_employee_neither_read_nor_write(self):
		for role in ("portal_customer", self.an_account("employee", "Employee", "Employee Self Service")):
			with self.subTest(role=role):
				with self.assertRaises(frappe.PermissionError):
					self.save("VS", role=role)
				with as_role(role), self.assertRaises(frappe.PermissionError):
					company_holidays.read(self.company)
				with self.assertRaises(frappe.PermissionError):
					self.choose(self.people[0], "VS", role=role)
