# //// Neoffice — added file (no upstream equivalent): tests of the payroll's public holidays
# //// (public_holidays.py).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import datetime
import json
from unittest.mock import MagicMock, patch

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate

from hrms.regional.switzerland import public_holidays

EASTER_MONDAY = datetime.date(2027, 3, 29)  # not a legal holiday in Valais
SAINT_JOSEPH = datetime.date(2027, 3, 19)  # legal in Valais, a Friday
CORPUS_CHRISTI = datetime.date(2027, 5, 27)  # legal in Valais, a Thursday


def provider(entries):
	"""A requests.get answering like openholidaysapi.org."""
	response = MagicMock()
	response.text = json.dumps(entries)
	response.raise_for_status = MagicMock()
	return patch("requests.get", return_value=response)


def day(date, name, nationwide=False, codes=()):
	return {
		"startDate": str(date),
		"endDate": str(date),
		"name": [{"language": "FR", "text": name}],
		"nationwide": nationwide,
		"subdivisions": [{"code": code} for code in codes],
	}


PROVIDER_2027 = [
	day("2027-01-01", "Nouvel an", nationwide=True),
	day(EASTER_MONDAY, "Lundi de Pâques", codes=("CH-VS-MO", "CH-GE", "CH-VD")),
	day("2027-09-09", "Jeûne genevois", codes=("CH-GE",)),
]


class HolidaysCase(FrappeTestCase):
	def setUp(self):
		self.lang = frappe.local.lang
		frappe.local.lang = "fr"
		self.addCleanup(setattr, frappe.local, "lang", self.lang)
		self.addCleanup(frappe.db.rollback)
		# A French site, as osiris: since #1520 the names follow the site's language (System Settings),
		# and the site of the CI speaks English, where « Fête-Dieu » chose nothing.
		language = site_language("fr")
		language.start()
		self.addCleanup(language.stop)


class TestTheSources(HolidaysCase):
	def test_the_legal_holidays_of_the_canton_on_weekdays(self):
		legal = public_holidays.legal_holidays("VS", 2027)
		self.assertIn(SAINT_JOSEPH, legal)
		self.assertIn(CORPUS_CHRISTI, legal)
		self.assertNotIn(EASTER_MONDAY, legal)
		self.assertNotIn(datetime.date(2027, 8, 1), legal)  # a Sunday: the weekend covers it
		self.assertTrue(all(d.weekday() < 5 for d in legal))

	def test_local_holidays_are_the_providers_days_that_are_not_legal(self):
		with provider(PROVIDER_2027):
			local = public_holidays.local_holidays("VS", 2027)
		self.assertEqual(list(local), [EASTER_MONDAY])  # not New Year (legal), not Geneva's fast

	def test_a_provider_down_is_not_an_empty_year(self):
		with patch("requests.get", side_effect=ConnectionError("down")):
			self.assertIsNone(public_holidays.local_holidays("VS", 2027))


class TestTheHolidayList(HolidaysCase):
	LIST = "_Test Payroll Holidays VS"

	def rows(self):
		doc = frappe.get_doc("Holiday List", self.LIST)
		return {getdate(row.holiday_date): row for row in doc.holidays}

	def sync(self, choices, entries=PROVIDER_2027):
		with provider(entries):
			return public_holidays.sync_holiday_list(self.LIST, "VS", [2027], choices)

	def test_weekends_and_the_chosen_holidays_hand_typed_days_kept(self):
		frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": self.LIST,
				"from_date": "2027-01-01",
				"to_date": "2027-12-31",
				"holidays": [{"holiday_date": "2027-06-14", "description": "Sortie d'entreprise"}],
			}
		).insert(ignore_permissions=True)
		result = self.sync({"legal_off": ["Fête-Dieu"], "local_on": ["Lundi de Pâques"]})
		rows = self.rows()
		saturday = datetime.date(2027, 1, 2)
		self.assertEqual(rows[saturday].weekly_off, 1)
		self.assertEqual(len([r for r in rows.values() if r.weekly_off]), 104)  # 52 weeks + 2
		self.assertIn(SAINT_JOSEPH, rows)
		self.assertNotIn(CORPUS_CHRISTI, rows)  # unticked
		self.assertIn(EASTER_MONDAY, rows)  # ticked local day
		self.assertEqual(rows[datetime.date(2027, 6, 14)].description, "Sortie d'entreprise")
		self.assertEqual(result["unread_years"], [])

		# Unticked again: the local day goes, the hand-typed one stays.
		self.sync({"legal_off": [], "local_on": []})
		rows = self.rows()
		self.assertNotIn(EASTER_MONDAY, rows)
		self.assertIn(CORPUS_CHRISTI, rows)
		self.assertIn(datetime.date(2027, 6, 14), rows)

	def test_a_provider_down_keeps_the_local_days_already_chosen(self):
		self.sync({"local_on": ["Lundi de Pâques"]})
		with patch("requests.get", side_effect=ConnectionError("down")):
			result = public_holidays.sync_holiday_list(
				self.LIST, "VS", [2027], {"local_on": ["Lundi de Pâques"]}
			)
		self.assertEqual(result["unread_years"], [2027])
		self.assertIn(EASTER_MONDAY, self.rows())


class TestTheListSaysHowItWasWritten(HolidaysCase):
	"""Since 30.12.2026 the list holds its canton and its choice, and says which weekly day off is a public holiday too."""

	LIST = "_Test Payroll Holidays Of A Canton"
	NATIONAL_DAY = datetime.date(2026, 8, 1)  # a Saturday

	def sync(self, canton, choices=None, year=2027, **values):
		with provider(PROVIDER_2027 if year == 2027 else []):
			public_holidays.sync_holiday_list(self.LIST, canton, [year], choices, **values)
		return frappe.get_doc("Holiday List", self.LIST)

	def rows(self, doc):
		return {getdate(row.holiday_date): row for row in doc.holidays}

	def test_another_canton_takes_the_days_of_the_former_one_away_and_leaves_the_companys(self):
		doc = self.sync("VS", {"local_on": ["Lundi de Pâques"]})
		doc.append("holidays", {"holiday_date": "2027-06-14", "description": "Sortie d'entreprise"})
		doc.save(ignore_permissions=True)
		doc = self.sync("GE")
		rows = self.rows(doc)
		self.assertEqual((doc.country, doc.subdivision), ("CH", "GE"))
		self.assertNotIn(SAINT_JOSEPH, rows)
		self.assertNotIn(CORPUS_CHRISTI, rows)
		self.assertIn(EASTER_MONDAY, rows)  # legal in Geneva
		self.assertIn(datetime.date(2027, 6, 14), rows)

	def test_a_public_holiday_on_a_day_of_rest_keeps_its_name_and_is_marked(self):
		row = self.rows(self.sync("VS", year=2026))[self.NATIONAL_DAY]
		self.assertEqual((row.weekly_off, row.ch_public_holiday), (1, 1))
		self.assertNotEqual(row.description, "Samedi")
		other = self.rows(self.sync("VS", year=2026))[datetime.date(2026, 8, 8)]
		self.assertEqual((other.weekly_off, other.ch_public_holiday, other.description), (1, 0, "Samedi"))

	def test_a_company_that_works_on_saturday_closes_on_the_public_holiday_only(self):
		rows = self.rows(self.sync("VS", year=2026, weekly={6}))
		self.assertEqual(
			(rows[self.NATIONAL_DAY].weekly_off, rows[self.NATIONAL_DAY].ch_public_holiday), (0, 0)
		)
		self.assertNotIn(datetime.date(2026, 8, 8), rows)
		# written again by the monthly job, which knows nothing of the week: the days of rest stay the list's
		self.assertNotIn(datetime.date(2026, 8, 8), self.rows(self.sync("VS", year=2026)))

	def test_a_list_without_the_payroll_has_its_next_year_with_its_own_choice(self):
		self.sync("VS", {"legal_off": ["Saint-Joseph"]})
		written = public_holidays._lists_with_their_choice()
		self.assertEqual(written[self.LIST][0], "VS")
		with (
			provider([]),
			patch.object(public_holidays, "nowdate", return_value="2027-12-01"),
			patch.object(
				public_holidays, "_lists_with_their_choice", return_value={self.LIST: written[self.LIST]}
			),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(frappe.db, "commit"),
		):
			public_holidays.top_up_holiday_lists()
		rows = self.rows(frappe.get_doc("Holiday List", self.LIST))
		self.assertNotIn(datetime.date(2028, 3, 19), rows if datetime.date(2028, 3, 19).weekday() < 5 else {})
		self.assertIn(datetime.date(2028, 6, 15), rows)  # Corpus Christi, a Thursday


class TestTheCompanyList(HolidaysCase):
	def test_the_company_and_the_employees_following_it_get_the_list(self):
		from hrms.regional.switzerland.company_setup import _default_config

		company = frappe.db.get_value("Company", {"country": "Switzerland"}, "name")
		if not company:
			self.skipTest("no Swiss company")
		config = _default_config(company) or (
			frappe.get_doc({"doctype": "Swiss Social Insurance Config", "company": company, "canton": "VS"})
			.insert(ignore_permissions=True)
			.name
		)
		previous = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": "_Test Previous Company List",
				"from_date": "2027-01-01",
				"to_date": "2027-12-31",
			}
		).insert(ignore_permissions=True)
		own = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": "_Test Employee Own List",
				"from_date": "2027-01-01",
				"to_date": "2027-12-31",
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Company", company, "default_holiday_list", previous.name)
		frappe.db.set_value("Swiss Social Insurance Config", config, "holiday_list", None)
		# A list the company already has keeps its years: the one this test reads starts from nothing
		there = public_holidays.holiday_list_name(company, "VS")
		if frappe.db.exists("Holiday List", there):
			frappe.delete_doc("Holiday List", there, force=True)
		followers = frappe.get_all("Employee", filters={"company": company, "status": "Active"}, pluck="name")
		if len(followers) < 2:
			self.skipTest("the company needs two active employees")
		frappe.db.set_value("Employee", followers[0], "holiday_list", previous.name)
		frappe.db.set_value("Employee", followers[1], "holiday_list", own.name)

		with provider(PROVIDER_2027), patch.object(public_holidays, "nowdate", return_value="2027-02-01"):
			result = public_holidays.apply_company_holidays(company, config, "VS", {"local_on": []})

		name = result["holiday_list"]
		self.assertEqual(frappe.db.get_value("Company", company, "default_holiday_list"), name)
		self.assertEqual(frappe.db.get_value("Swiss Social Insurance Config", config, "holiday_list"), name)
		self.assertEqual(frappe.db.get_value("Employee", followers[0], "holiday_list"), name)
		self.assertEqual(frappe.db.get_value("Employee", followers[1], "holiday_list"), own.name)
		doc = frappe.get_doc("Holiday List", name)
		self.assertEqual(
			(getdate(doc.from_date), getdate(doc.to_date)),
			(datetime.date(2027, 1, 1), datetime.date(2028, 12, 31)),
		)


def site_language(lang):
	"""The site's language (System Settings), every other single value read as it is."""
	real = frappe.db.get_single_value

	def get_single_value(doctype, field, *args, **kwargs):
		if (doctype, field) == ("System Settings", "language"):
			return lang
		return real(doctype, field, *args, **kwargs)

	return patch.object(frappe.db, "get_single_value", side_effect=get_single_value)


class TestTheLanguageOfTheNames(HolidaysCase):
	"""The names are written in the site's language, also by the monthly top-up: a background job runs
	with frappe.local.lang = "en" whatever the site speaks, and rewrote a French list in English
	(#1520). The choices are kept by name: in English they matched nothing."""

	LIST = "_Test Payroll Holidays Language"

	def test_a_job_writes_the_legal_holidays_in_the_sites_language(self):
		frappe.local.lang = "en"  # what a background job holds
		with site_language("fr"):
			self.assertEqual(
				public_holidays.legal_holidays("VS", 2027)[datetime.date(2027, 1, 1)], "Nouvel An"
			)
		with site_language("de"):
			self.assertEqual(
				public_holidays.legal_holidays("VS", 2027)[datetime.date(2027, 1, 1)], "Neujahrstag"
			)

	def test_a_job_writes_the_weekends_and_keeps_the_choices_made_in_french(self):
		frappe.local.lang = "en"
		samedi = frappe._("Saturday", lang="fr")
		self.assertNotEqual(samedi, "Saturday")  # the catalogue has it: otherwise this test proves nothing
		with site_language("fr"), provider(PROVIDER_2027):
			public_holidays.sync_holiday_list(
				self.LIST, "VS", [2027], {"legal_off": ["Fête-Dieu"], "local_on": ["Lundi de Pâques"]}
			)
		doc = frappe.get_doc("Holiday List", self.LIST)
		rows = {getdate(row.holiday_date): row for row in doc.holidays}
		self.assertEqual(rows[datetime.date(2027, 1, 2)].description, samedi)
		self.assertEqual(rows[datetime.date(2027, 1, 1)].description, "Nouvel An")
		self.assertIn(EASTER_MONDAY, rows)  # the local day chosen by its French name
		self.assertNotIn(CORPUS_CHRISTI, rows)  # the legal day unticked by its French name


# //// Neoffice — every list somebody is planned against reaches ahead (05.12.2026): a list that stopped on 31.12 left
# //// January's Sundays and New Year proposed for appointments.
class TestEveryListInUseReachesAhead(HolidaysCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from hrms.regional.switzerland.setup import get_custom_fields

		fields = get_custom_fields().get("Holiday List")
		if fields:
			create_custom_fields({"Holiday List": fields})

	def ending_list(self, name, weekdays=(5, 6), public=(), **more):
		"""A list of 2026 closing `weekdays` every week and the `public` (date, name) days."""
		doc = frappe.get_doc(
			{
				"doctype": "Holiday List",
				"holiday_list_name": name,
				"from_date": "2026-01-01",
				"to_date": "2026-12-31",
				**more,
			}
		)
		taken = {getdate(date) for date, _label in public}
		for date, label in public:
			doc.append("holidays", {"holiday_date": date, "description": label, "weekly_off": 0})
		one = datetime.date(2026, 1, 1)
		while one.year == 2026:
			if one.weekday() in weekdays and one not in taken:
				doc.append("holidays", {"holiday_date": one, "description": "weekly", "weekly_off": 1})
			one += datetime.timedelta(days=1)
		return doc.insert(ignore_permissions=True).name

	def extended(self, name, today="2026-07-01"):
		with patch.object(public_holidays, "nowdate", return_value=today):
			public_holidays.extend_holiday_list(name, public_holidays.reach(today))
		doc = frappe.get_doc("Holiday List", name)
		return doc, {getdate(row.holiday_date): row.weekly_off for row in doc.holidays}

	def vaud(self, left_open=()):
		"""Vaud's legal holidays of 2026 as a company's list holds them, but those it works."""
		return [
			(date, label)
			for date, label in public_holidays.legal_holidays("VD", 2026).items()
			if label not in left_open
		]

	def test_a_year_is_added_with_the_weekly_days_and_the_cantons_holidays(self):
		name = self.ending_list("_Test Ending Vaud", public=self.vaud(), country="CH", subdivision="VD")
		doc, days = self.extended(name)
		self.assertEqual(getdate(doc.to_date), datetime.date(2027, 12, 31))
		self.assertEqual(days[datetime.date(2027, 1, 1)], 0)  # New Year, a Friday
		self.assertEqual(days[datetime.date(2027, 3, 29)], 0)  # Easter Monday, on its new date
		self.assertEqual(days[datetime.date(2027, 1, 17)], 1)  # a Sunday
		self.assertEqual(days[datetime.date(2027, 1, 16)], 1)  # a Saturday
		self.assertNotIn(datetime.date(2027, 1, 18), days)  # a Monday somebody works
		said = frappe.get_all(
			"Comment",
			filters={"reference_doctype": "Holiday List", "reference_name": name, "comment_type": "Info"},
			pluck="content",
		)
		self.assertTrue(any("VD" in text for text in said), said)

	def test_what_the_company_works_stays_worked_and_its_own_days_are_not_repeated(self):
		fast = public_holidays.legal_holidays("VD", 2026)[
			datetime.date(2026, 9, 21)
		]  # the Federal Fast Monday
		public = [*self.vaud(left_open=(fast,)), (datetime.date(2026, 5, 15), "Pont")]
		_doc, days = self.extended(
			self.ending_list("_Test Ending Own Days", public=public, country="CH", subdivision="VD")
		)
		self.assertNotIn(datetime.date(2027, 9, 20), days)  # still worked
		self.assertNotIn(datetime.date(2027, 5, 7), days)  # the bridge after Ascension is typed each year
		self.assertEqual(days[datetime.date(2027, 5, 6)], 0)  # Ascension

	def test_the_days_of_the_week_are_the_lists_own_and_no_canton_means_the_countrys_holidays(self):
		name = self.ending_list("_Test Ending Garage", weekdays=(6, 0))
		with patch.object(public_holidays, "canton_of", return_value=("CH", None)):
			_doc, days = self.extended(name)
		self.assertEqual(days[datetime.date(2027, 1, 18)], 1)  # a Monday
		self.assertNotIn(datetime.date(2027, 1, 16), days)  # a Saturday, worked
		self.assertEqual(days[datetime.date(2027, 5, 6)], 0)  # Ascension, the whole country
		self.assertNotIn(datetime.date(2027, 3, 26), days)  # Good Friday is a canton's

	def test_the_canton_is_the_payrolls_of_the_company_that_uses_the_list(self):
		company = frappe.db.get_value("Company", {"country": "Switzerland"}, "name")
		if not company:
			self.skipTest("no Swiss company")
		name = self.ending_list("_Test Ending Company")
		frappe.db.set_value("Company", company, "default_holiday_list", name)
		with patch.object(public_holidays, "_payroll_canton", return_value="VS"):
			self.assertEqual(public_holidays.canton_of(frappe.get_doc("Holiday List", name)), ("CH", "VS"))

	def test_only_the_lists_in_use_that_end_soon_are_taken_up(self):
		company = frappe.db.get_value("Company", {}, "name")
		soon = self.ending_list("_Test Ending Used")
		frappe.db.set_value("Company", company, "default_holiday_list", soon)
		unused = self.ending_list("_Test Ending Unused")
		until = public_holidays.reach("2026-07-01")
		self.assertIn(soon, public_holidays.lists_to_extend(until))
		self.assertNotIn(unused, public_holidays.lists_to_extend(until))
		# early in the year, December is further than the reach
		self.assertNotIn(soon, public_holidays.lists_to_extend(public_holidays.reach("2026-02-01")))
		frappe.db.set_value("Holiday List", soon, "ch_no_next_year", 1)
		self.assertNotIn(soon, public_holidays.lists_to_extend(until))

	def test_a_list_that_stopped_long_ago_is_written_from_this_year(self):
		doc, days = self.extended(self.ending_list("_Test Ending Long Ago"), today="2028-03-01")
		self.assertEqual(getdate(doc.to_date), datetime.date(2028, 12, 31))
		self.assertNotIn(datetime.date(2027, 6, 6), days)  # a Sunday of the year gone
		self.assertEqual(days[datetime.date(2028, 1, 2)], 1)  # a Sunday of this year

	def test_the_daily_job_goes_on_past_a_list_it_cannot_write(self):
		good = self.ending_list("_Test Ending Job")
		with (
			patch.object(public_holidays, "nowdate", return_value="2026-07-01"),
			patch.object(public_holidays, "lists_to_extend", return_value=["_Test No Such List", good]),
			patch.object(frappe.db, "commit"),
			patch.object(frappe.db, "rollback"),
			patch.object(frappe, "log_error") as logged,
		):
			public_holidays.extend_holiday_lists_in_use()
		self.assertEqual(
			getdate(frappe.db.get_value("Holiday List", good, "to_date")), datetime.date(2027, 12, 31)
		)
		logged.assert_called_once()

	def test_the_job_runs_every_day(self):
		self.assertIn(
			"hrms.regional.switzerland.public_holidays.extend_holiday_lists_in_use",
			frappe.get_hooks("scheduler_events", app_name="hrms")["daily"],
		)


class TestTheListChosenOnTheFile(FrappeTestCase):
	"""A person chooses a list on the file of an employee, or takes it off: hrms counts with that one, on 15 and on 16."""

	def setUp(self):
		self.addCleanup(frappe.db.rollback)
		# Of last year on: a list that starts in February is not read yet in January
		year = getdate().year - 1
		self.lists = [
			frappe.get_doc(
				{
					"doctype": "Holiday List",
					"holiday_list_name": f"_Test Chosen {letter}",
					"from_date": f"{year}-{month}-01",
					"to_date": f"{year + 2}-12-31",
				}
			)
			.insert(ignore_permissions=True)
			.name
			for letter, month in (("A", "01"), ("B", "01"), ("C", "02"))
		]
		self.company = frappe.db.get_value("Company", {}, "name")
		self.employee = frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": "_TestChosenList",
				"company": self.company,
				"gender": frappe.db.get_value("Gender", {}, "name"),
				"date_of_birth": "1990-01-01",
				"date_of_joining": "2020-01-01",
				"holiday_list": self.lists[0],
			}
		).insert(ignore_permissions=True)

	def read(self):
		from erpnext.setup.doctype.employee.employee import get_holiday_list_for_employee

		return get_holiday_list_for_employee(self.employee.name, raise_exception=False)

	def choose(self, name):
		self.employee.reload()
		self.employee.holiday_list = name
		self.employee.save(ignore_permissions=True)
		return self.read()

	def test_the_list_of_the_file_is_the_one_read(self):
		first, second, later = self.lists
		self.assertEqual(self.read(), first)
		self.assertEqual(self.choose(second), second)
		self.assertEqual(self.choose(later), later)
		self.assertEqual(self.choose(first), first)  # it starts before the one it replaces

	def test_a_file_without_a_list_follows_the_company(self):
		company = frappe.get_doc("Company", self.company)
		company.default_holiday_list = self.lists[1]
		company.save(ignore_permissions=True)
		self.assertEqual(self.choose(None), self.lists[1])
