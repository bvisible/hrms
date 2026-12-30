# //// Neoffice — added file (no upstream equivalent): the payroll's Holiday List — the weekends and
# //// the public holidays of the company's canton, chosen once in the company payroll setup.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The payroll's Holiday List: weekends and the public holidays of the company's canton.

HRMS counts working days against the employee's holiday list, the company's by default: a week of
vacation is five days only when Saturdays and Sundays are in it, and the working days of a month —
proration, unpaid leave — only leave out the public holidays that are listed. A list typed by hand
gets the movable days wrong (Easter Monday, Ascension, Whit Monday, Corpus Christi), and each
canton has its own.

Two sources, compared on 2027 for VS, GE, ZH, VD and TI:
- python-holidays, already in ERPNext (the Holiday List's "Add local holidays"): the canton's legal
  public holidays, offline. Proposed ticked.
- openholidaysapi.org, the source of the webshop's store hours (webshop.webshop.utils.holidays):
  also the days observed in part of a canton only, under its district codes — Easter and Whit
  Monday in Valais, the city of Zurich's Sechseläuten. Proposed unticked: the company says whether
  it closes those days.

The choice is kept on the company's social insurance configuration by holiday NAME, since the
dates move, and a monthly job writes each new year before it starts. This list is the payroll's
own: the webshop's holds the shop's closing days only, and would close the shop every weekend if
the two were shared.

Since 30.12.2026 the page « Working hours and public holidays » sets the same list without the payroll (company_holidays.py):
the canton and the choice are then read on the list itself (its region, CHOICES), and a public holiday that falls on a weekly
day off is marked (PUBLIC_MARK), for whoever works that day of the week. A company may follow several cantons: their days are put
together in one list, a day two of them share written once; CHOICES names the cantons, the region of the list is the first.

Any other list somebody is planned against (a company's default, an employee's) gets its next year
too, from a daily job, six months before it ends: its days of the week and the legal holidays it
closes (extend_holiday_lists_in_use).
"""

import datetime
import json
from collections import Counter

import frappe
from frappe import _
from frappe.utils import add_days, add_months, add_years, cint, formatdate, getdate, nowdate

OPENHOLIDAYS_ENDPOINT = "https://openholidaysapi.org/PublicHolidays"
TIMEOUT = 20
WEEKEND = ((5, "Saturday"), (6, "Sunday"))
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# How far ahead a list somebody is planned against must reach, and the Holiday List box that leaves one as it is.
MONTHS_AHEAD = 6
OPT_OUT = "ch_no_next_year"
# On the Holiday List: the choice it was written with (JSON). On its rows: a weekly day off that is a public holiday too.
CHOICES = "ch_holiday_choices"
PUBLIC_MARK = "ch_public_holiday"
# The language python-holidays and the provider give the names in, by the site's language.
LANGUAGES = {"fr": "fr", "de": "de", "it": "it", "en": "en_US"}


def _language():
	"""The language the holiday names are written in: the site's.

	The names are the company's, read by everyone on the site. And the monthly top-up runs in a
	background job, where ``frappe.local.lang`` is "en" whatever the site speaks: on 01.10.2026 it
	rewrote a French company's list in English (« Christmas Day », « Saturday », #1520).
	"""
	return (frappe.db.get_single_value("System Settings", "language") or frappe.local.lang or "fr")[:2]


def every_legal_holiday(canton, year, language=None):
	"""{date: name} of the canton's legal public holidays, those of a weekend included (python-holidays)."""
	from holidays import country_holidays

	language = LANGUAGES.get(language or _language(), "fr")
	return dict(sorted(country_holidays("CH", subdiv=canton, years=int(year), language=language).items()))


def legal_holidays(canton, year, language=None):
	"""{date: name} of the canton's legal public holidays falling on a weekday.

	A holiday on a Saturday or a Sunday is already a day off: the weekend row covers it.
	"""
	return {
		day: name for day, name in every_legal_holiday(canton, year, language).items() if day.weekday() < 5
	}


def _provider_entries(year, language, timeout=TIMEOUT):
	"""What openholidaysapi.org answers for the whole country, or None when it cannot be read."""
	import requests

	try:
		response = requests.get(
			OPENHOLIDAYS_ENDPOINT,
			params={
				"countryIsoCode": "CH",
				"languageIsoCode": language,
				"validFrom": f"{int(year)}-01-01",
				"validTo": f"{int(year)}-12-31",
			},
			timeout=timeout,
		)
		response.raise_for_status()
		# The provider has answered with a raw control character inside a string (webshop).
		return json.loads(response.text, strict=False)
	except Exception as exc:
		frappe.log_error("Public holidays: provider unreachable", f"{type(exc).__name__}: {exc}")
		return None


def _provider_days(canton, year, language=None, entries=None):
	"""{date: name} of every day openholidaysapi.org lists for the canton or a district in it.

	None, not an empty dict, when the provider cannot be read: an outage must never read as "no
	local holiday this year" and remove the ones already chosen. ``entries``: its answer, when it
	was read already (company_holidays.py keeps it a few days).
	"""
	language = (language or _language()).upper()
	if entries is None:
		entries = _provider_entries(year, language)
	if entries is None:
		return None

	found = {}
	subdivision = f"CH-{canton}"
	for entry in entries:
		codes = [row.get("code") or "" for row in entry.get("subdivisions") or []]
		if not entry.get("nationwide") and not any(
			code == subdivision or code.startswith(subdivision + "-") for code in codes
		):
			continue
		names = entry.get("name") or []
		name = next(
			(n.get("text") for n in names if (n.get("language") or "").upper() == language),
			names[0].get("text") if names else "",
		)
		day, last = getdate(entry.get("startDate")), getdate(entry.get("endDate") or entry.get("startDate"))
		while day <= last:
			if day.weekday() < 5:
				found.setdefault(day, (name or "").strip())
			day = getdate(add_days(day, 1))
	return found


def local_holidays(canton, year, language=None, entries=None):
	"""{date: name} of the weekdays observed in part of the canton only: listed by the provider,
	not legal holidays of the canton. None when the provider cannot be read."""
	days = _provider_days(canton, year, language, entries)
	if days is None:
		return None
	legal = legal_holidays(canton, year, language)
	return {day: name for day, name in sorted(days.items()) if day not in legal}


def _choices(value):
	"""What was chosen: the legal days worked, the local ones closed, by name; the cantons when there are several; and, for the
	list of the people of some of them only, the company's list it is made from (``of``)."""
	if isinstance(value, str):
		value = json.loads(value or "{}")
	value = value or {}
	out = {"legal_off": list(value.get("legal_off") or []), "local_on": list(value.get("local_on") or [])}
	for key in ("cantons", "of"):
		if value.get(key):
			out[key] = value[key]
	return out


def cantons_followed(doc):
	"""The cantons a list was written for, the first being its region; none for a list of another country or typed by hand."""
	if not doc or doc.get("country") != "CH":
		return []
	return _choices(doc.get(CHOICES)).get("cantons") or ([doc.subdivision] if doc.get("subdivision") else [])


def _cantons(value):
	return [value] if isinstance(value, str) else list(dict.fromkeys(value))


def chosen_holidays(canton, year, choices=None, language=None, entries=None):
	"""{date: name} of the public holidays the company closes, and whether the provider was read.

	The legal ones unless unticked (``legal_off``), the local ones only when ticked (``local_on``),
	both by name. Several cantons: the days of each, one they share only once.
	"""
	choices = _choices(choices)
	days, read = {}, True
	for one in _cantons(canton):
		legal = legal_holidays(one, year, language)
		local = local_holidays(one, year, language, entries)
		read = read and local is not None
		found = {day: name for day, name in legal.items() if name not in choices["legal_off"]}
		found.update({day: name for day, name in (local or {}).items() if name in choices["local_on"]})
		days = {**found, **days}
	return days, read


@frappe.whitelist()
def get_proposed_holidays(company, canton, year=None):
	"""What the company payroll setup shows: each public holiday of the year, legal or local, ticked
	as the company chose before (legal ones by default)."""
	from hrms.regional.switzerland.company_setup import _check_permissions, _default_config

	_check_permissions(company)
	year = int(year or getdate(nowdate()).year)
	config = _default_config(company)
	choices = _choices(
		frappe.db.get_value("Swiss Social Insurance Config", config, "holiday_choices") if config else None
	)
	legal = legal_holidays(canton, year)
	local = local_holidays(canton, year)
	rows = [
		{"date": str(day), "name": name, "legal": 1, "chosen": int(name not in choices["legal_off"])}
		for day, name in legal.items()
	]
	rows += [
		{"date": str(day), "name": name, "legal": 0, "chosen": int(name in choices["local_on"])}
		for day, name in (local or {}).items()
	]
	return {
		"year": year,
		"holidays": sorted(rows, key=lambda row: row["date"]),
		"provider_read": local is not None,
		"holiday_list": frappe.db.get_value("Swiss Social Insurance Config", config, "holiday_list")
		if config
		else None,
	}


def holiday_list_name(company, canton):
	return _("Public holidays {0} — {1}").format(canton, company)


def sync_holiday_list(list_name, canton, years, choices=None, weekly=None, answers=None):
	"""Write the weekly days off and the chosen public holidays of ``years`` into the Holiday List.

	The list is created when missing and widened to the years. Within the years, a row this
	function would write is rewritten: every weekend, and every day either source lists — a
	holiday unticked since goes away, and so do those of the canton the list followed before. Any
	other row was typed by hand and stays. A year whose provider could not be read keeps its
	non-legal rows as they were. ``weekly``: the days of the week the list closes (Monday is 0);
	without it, those of a list this function wrote before, else Saturday and Sunday. ``canton``:
	one, or several. ``answers``: {year: the provider's answer, None when it was silent}, when the
	caller read it already; each year is asked once.
	"""
	cantons = _cantons(canton)
	years = sorted({int(year) for year in years})
	first, last = datetime.date(years[0], 1, 1), datetime.date(years[-1], 12, 31)
	if frappe.db.exists("Holiday List", list_name):
		doc = frappe.get_doc("Holiday List", list_name)
	else:
		doc = frappe.new_doc("Holiday List")
		doc.holiday_list_name = list_name
	if weekly is None:
		weekly = (weekly_days(doc) if doc.get(CHOICES) else None) or {weekday for weekday, _label in WEEKEND}
	before = set(cantons_followed(doc)) - set(cantons)
	doc.country, doc.subdivision = "CH", cantons[0]
	choices = {**_choices(choices), "cantons": cantons}
	if len(cantons) == 1:
		del choices["cantons"]
	if doc.meta.has_field(CHOICES):
		doc.set(CHOICES, json.dumps(choices))
	doc.from_date = min(getdate(doc.from_date), first) if doc.get("from_date") else first
	doc.to_date = max(getdate(doc.to_date), last) if doc.get("to_date") else last
	doc.weekly_off = "Sunday"

	language = _language()
	written, owned, unread = {}, set(), set()
	answers = {} if answers is None else answers
	for year in years:
		if year not in answers:
			answers[year] = _provider_entries(year, language.upper())
		if answers[year] is None:
			unread.add(year)
		# A silent provider is not asked again for each canton: no local day is known for sure
		entries = answers[year] or []
		chosen, _read = chosen_holidays(cantons, year, choices, entries=entries)
		for one in [*cantons, *before]:
			owned.update(legal_holidays(one, year))
			owned.update(local_holidays(one, year, entries=entries))
		written.update({day: (name, 0, 0) for day, name in chosen.items()})
		legal = {
			day: name for one in reversed(cantons) for day, name in every_legal_holiday(one, year).items()
		}
		public = {day: name for day, name in {**legal, **chosen}.items() if name not in choices["legal_off"]}
		day = datetime.date(year, 1, 1)
		while day.year == year:
			if day.weekday() in weekly:
				label = public.get(day) or _(WEEKDAYS[day.weekday()], lang=language)
				written[day] = (label, 1, int(day in public))
			elif day in public:  # a Saturday the company works: its public holiday closes it all the same
				written[day] = (public[day], 0, 0)
			day += datetime.timedelta(days=1)

	kept = []
	for row in doc.get("holidays") or []:
		day = getdate(row.holiday_date)
		if day.year not in years:
			kept.append(row)
		elif day in written or cint(row.weekly_off):
			continue
		elif day in owned:
			continue
		elif day.year in unread and day not in written:
			kept.append(row)  # perhaps a local holiday chosen before: the provider cannot say
		else:
			kept.append(row)  # typed by hand
	doc.set("holidays", [])
	for row in kept:
		doc.append(
			"holidays",
			{
				"holiday_date": row.holiday_date,
				"description": row.description,
				"weekly_off": row.weekly_off,
				"is_half_day": row.get("is_half_day"),
				PUBLIC_MARK: row.get(PUBLIC_MARK),
			},
		)
	days_kept = {getdate(row.holiday_date) for row in kept}
	for day, (name, weekly_off, public_too) in written.items():
		if day not in days_kept:
			doc.append(
				"holidays",
				{
					"holiday_date": day,
					"description": name,
					"weekly_off": weekly_off,
					PUBLIC_MARK: public_too,
				},
			)
	doc.flags.ignore_permissions = True
	doc.save()
	return {
		"holiday_list": doc.name,
		"public_holidays": sum(1 for _name, weekly_off, _public in written.values() if not weekly_off),
		"years": years,
		"unread_years": sorted(unread),
	}


# //// Neoffice — 16: hrms reads an employee's holidays from "Holiday List Assignment" only. It no longer reads
# //// Employee.holiday_list nor Company.default_holiday_list (its patch copied them once, at the upgrade), so what our
# //// Swiss screens write in those fields is written as an assignment too. On Frappe 15 the doctype does not exist.
def assign_holiday_list(applicable_for: str, assigned_to: str, holiday_list: str | None) -> str | None:
	"""Make `holiday_list` the list of this employee or company, from the list's first day. Returns the assignment."""
	if not (assigned_to and holiday_list) or not frappe.db.exists("DocType", "Holiday List Assignment"):
		return None
	start = frappe.db.get_value("Holiday List", holiday_list, "from_date")
	current = frappe.db.get_value(
		"Holiday List Assignment",
		{"assigned_to": assigned_to, "from_date": start, "docstatus": 1},
		["name", "holiday_list"],
		as_dict=True,
	)
	if current and current.holiday_list == holiday_list:
		return current.name
	if current:
		previous = frappe.get_doc("Holiday List Assignment", current.name)
		previous.flags.ignore_permissions = True
		previous.cancel()
	assignment = frappe.new_doc("Holiday List Assignment")
	assignment.update(
		{
			"applicable_for": applicable_for,
			"assigned_to": assigned_to,
			"employee_company": frappe.db.get_value("Employee", assigned_to, "company")
			if applicable_for == "Employee"
			else None,
			"holiday_list": holiday_list,
			"from_date": start,
		}
	)
	# The caller was allowed to set the field this stands for: an HR User may hire, but not create an assignment.
	assignment.flags.ignore_permissions = True
	assignment.insert()
	assignment.submit()
	return assignment.name


def apply_company_holidays(company, config, canton, choices, assign=True):
	"""Write the company's payroll Holiday List for this year and the next, keep the choice on the
	social insurance configuration and, when ``assign``, make it the company's and the employees'
	list — only the employees who followed the company's previous list or had none."""
	year = getdate(nowdate()).year
	current = frappe.db.get_value("Swiss Social Insurance Config", config, "holiday_list")
	name = current or holiday_list_name(company, canton)
	cantons, choices = _with_the_other_cantons(name, canton, choices, year)
	result = sync_holiday_list(name, cantons, [year, year + 1], choices)
	frappe.db.set_value(
		"Swiss Social Insurance Config",
		config,
		{"holiday_list": result["holiday_list"], "holiday_choices": json.dumps(_choices(choices))},
	)
	result["employees"] = 0
	if assign:
		previous = frappe.db.get_value("Company", company, "default_holiday_list")
		result["employees"] = follow_as_a_company(company, result["holiday_list"], previous)
	return result


def _with_the_other_cantons(name, canton, choices, year):
	"""The payroll's setup shows one canton. Where the company's list follows others too (company_holidays.py), they stay, with what
	was chosen for the days the setup did not show."""
	choices = _choices(choices)
	doc = frappe.get_doc("Holiday List", name) if frappe.db.exists("Holiday List", name) else None
	followed = cantons_followed(doc)
	if len(followed) < 2 or canton not in followed:
		return [canton], choices
	shown = {*every_legal_holiday(canton, year).values(), *(local_holidays(canton, year) or {}).values()}
	before = _choices(doc.get(CHOICES))
	for key in ("legal_off", "local_on"):
		choices[key] += [one for one in before[key] if one not in shown and one not in choices[key]]
	return followed, choices


def follow_as_a_company(company, name, previous=None):
	"""``name`` is the list of the company, and of its employees who followed ``previous`` or had none. How many they are."""
	frappe.db.set_value("Company", company, "default_holiday_list", name)
	follow = (
		assign_holiday_list if name == previous else replace_the_assignment
	)  # //// Neoffice — 16, see the functions
	follow("Company", company, name)
	followers = frappe.get_all(
		"Employee",
		filters={"company": company, "status": "Active"},
		or_filters=[["holiday_list", "is", "not set"], ["holiday_list", "=", previous or ""]],
		pluck="name",
	)
	for employee in followers:
		frappe.db.set_value("Employee", employee, "holiday_list", name)
		follow("Employee", employee, name)
	return len(followers)


def top_up_holiday_lists():
	"""Monthly: every company payroll list holds this year and the next, as chosen in the setup."""
	year = getdate(nowdate()).year
	written = _lists_with_their_choice()
	for config in frappe.get_all(
		"Swiss Social Insurance Config",
		filters={"holiday_list": ["is", "set"]},
		fields=["name", "canton", "holiday_list", "holiday_choices"],
	):
		if config.canton and frappe.db.exists("Holiday List", config.holiday_list):
			# the canton of the list first: the holidays may follow another one than the payroll's
			written.setdefault(config.holiday_list, (config.canton, config.holiday_choices))
	for name, (canton, choices) in written.items():
		try:
			sync_holiday_list(name, canton, [year, year + 1], choices)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error("Public holidays: yearly top-up failed", frappe.get_traceback())


def _lists_with_their_choice():
	"""{list: (canton, choices)} of the lists that hold both (company_holidays.py), a list told to stop left out."""
	if not frappe.db.has_column("Holiday List", CHOICES):
		return {}
	filters = {CHOICES: ["is", "set"], "country": "CH", "subdivision": ["is", "set"]}
	if frappe.db.has_column("Holiday List", OPT_OUT):
		filters[OPT_OUT] = 0
	rows = frappe.get_all("Holiday List", filters=filters, fields=["name", "subdivision", CHOICES])
	return {
		row.name: (_choices(row[CHOICES]).get("cantons") or row.subdivision, row[CHOICES]) for row in rows
	}


# //// Neoffice — added (05.12.2026): every list somebody is planned against reaches ahead, not only the
# //// payroll's. A list that stopped on 31.12 left January's Sundays and New Year proposed for appointments.
def reach(today=None):
	"""The day a list in use must reach: MONTHS_AHEAD from today."""
	return getdate(add_months(today or nowdate(), MONTHS_AHEAD))


def lists_to_extend(until):
	"""The Holiday Lists somebody is planned against that stop before ``until``: a company's default
	or an active employee's. The payroll's own lists are left to top_up_holiday_lists."""
	used = set(
		frappe.get_all(
			"Company", filters={"default_holiday_list": ["is", "set"]}, pluck="default_holiday_list"
		)
	)
	used.update(
		frappe.get_all(
			"Employee", filters={"status": "Active", "holiday_list": ["is", "set"]}, pluck="holiday_list"
		)
	)
	if frappe.db.table_exists("Swiss Social Insurance Config"):
		used.difference_update(
			frappe.get_all(
				"Swiss Social Insurance Config",
				filters={"holiday_list": ["is", "set"], "canton": ["is", "set"]},
				pluck="holiday_list",
			)
		)
	used.difference_update(_lists_with_their_choice())
	if not used:
		return []
	filters = {"name": ["in", sorted(used)], "to_date": ["<", getdate(until)]}
	if frappe.db.has_column("Holiday List", OPT_OUT):
		filters[OPT_OUT] = 0
	return frappe.get_all("Holiday List", filters=filters, pluck="name", order_by="name")


def _last_year(doc):
	"""(first, last) day of the last twelve months the list covers."""
	end = getdate(doc.to_date)
	return max(getdate(doc.from_date), getdate(add_days(add_years(end, -1), 1))), end


def weekly_days(doc):
	"""The days of the week a list closes, as numbers (Monday is 0), read from its last twelve months:
	a day closed at least every other week. A single day closed once is not one of them."""
	start, end = _last_year(doc)
	weeks = ((end - start).days + 1) / 7
	closed = Counter(
		getdate(row.holiday_date).weekday()
		for row in doc.holidays
		if cint(row.weekly_off) and start <= getdate(row.holiday_date) <= end
	)
	return {weekday for weekday, count in closed.items() if count * 2 >= weeks}


def _companies_using(list_name):
	"""The companies whose default list it is, else those of the active employees who follow it."""
	companies = frappe.get_all(
		"Company", filters={"default_holiday_list": list_name}, pluck="name", order_by="name"
	)
	if companies:
		return companies
	followers = frappe.get_all(
		"Employee", filters={"holiday_list": list_name, "status": "Active"}, pluck="company"
	)
	return [company for company, _people in Counter(followers).most_common()]


def _payroll_canton(company):
	if not frappe.db.table_exists("Swiss Social Insurance Config"):
		return None
	rows = frappe.get_all(
		"Swiss Social Insurance Config",
		filters={"company": company, "canton": ["is", "set"]},
		pluck="canton",
		order_by="is_default desc",
		limit=1,
	)
	return rows[0] if rows else None


def _address_canton(company):
	"""The canton of the company's address, read from its postal code (the ERP's Swiss postal codes)."""
	if not frappe.db.table_exists("Pincode"):
		return None
	rows = frappe.db.sql(
		"""SELECT a.pincode FROM `tabAddress` a JOIN `tabDynamic Link` dl
		ON dl.parent = a.name AND dl.parenttype = 'Address'
		WHERE dl.link_doctype = 'Company' AND dl.link_name = %s AND COALESCE(a.disabled, 0) = 0
		ORDER BY a.is_your_company_address DESC, a.is_primary_address DESC, a.modified DESC LIMIT 1""",
		company,
	)
	pincode = (rows[0][0] or "").strip() if rows else ""
	if not pincode:
		return None
	cantons = set(frappe.get_all("Pincode", filters={"pincode": pincode}, pluck="canton_code"))
	cantons = {(canton or "").strip().upper() for canton in cantons} - {""}
	# a postal code shared by two cantons says neither
	return cantons.pop() if len(cantons) == 1 else None


def canton_of(doc):
	"""(country code, canton) whose public holidays a list follows: its own country and region, else
	the payroll's canton or the postal code of a company that uses it. The country is None for a
	company outside Switzerland whose list names none; the canton is None when nothing says it."""
	country = (doc.get("country") or "").strip().upper()
	if country and country != "CH":
		return country, doc.get("subdivision") or None
	if doc.get("subdivision"):
		return "CH", doc.subdivision
	companies = _companies_using(doc.name)
	if not country and companies:
		if (frappe.db.get_value("Company", companies[0], "country") or "Switzerland") != "Switzerland":
			return None, None
	for company in companies:
		canton = _payroll_canton(company) or _address_canton(company)
		if canton:
			return "CH", canton
	return "CH", None


def _worked_holidays(doc, canton):
	"""The names of the legal holidays the company works: those on a day the list's last twelve months
	leave open. None of them for a list that closes no legal holiday at all: it never listed any."""
	start, end = _last_year(doc)
	listed = {getdate(row.holiday_date) for row in doc.holidays}
	closed, worked = set(), set()
	for year in range(start.year, end.year + 1):
		for day, name in legal_holidays(canton, year).items():
			if start <= day <= end:
				(closed if day in listed else worked).add(name)
	return worked - closed if closed else set()


def _what_was_added(first, last, weekly, public, country, canton):
	language = _language()
	period = f"{formatdate(first)} – {formatdate(last)}"
	if country != "CH":
		said = _(
			"Neoffice added the period {0} to this list, with its days of the week ({1} days). Add the public holidays by hand.",
			lang=language,
		).format(period, weekly)
	elif canton:
		said = _(
			"Neoffice added the period {0} to this list: {1} weekly days off and {2} public holidays of the canton {3}. Check the dates and add your own closing days.",
			lang=language,
		).format(period, weekly, public, canton)
	else:
		said = _(
			"Neoffice added the period {0} to this list: {1} weekly days off and {2} public holidays of the whole country, as no canton is set. Choose the region of the list and check the dates.",
			lang=language,
		).format(period, weekly, public)
	return said + " " + _("Tick « Do not add the next year by itself » to stop this.", lang=language)


def extend_holiday_list(list_name, until):
	"""Add to a list the years it lacks to reach ``until``: its days of the week, and the legal public
	holidays it closes. Days typed by hand are not copied: only the company knows next year's bridge."""
	doc = frappe.get_doc("Holiday List", list_name)
	until, end = getdate(until), getdate(doc.to_date)
	if end >= until:
		return None
	january = datetime.date(getdate(nowdate()).year, 1, 1)
	weekly = weekly_days(doc)
	country, canton = canton_of(doc)
	worked = _worked_holidays(doc, canton) if country == "CH" else set()
	language = _language()
	listed = {getdate(row.holiday_date) for row in doc.holidays}
	first, added_weekly, added_public = None, 0, 0
	while end < until:
		start, end = getdate(add_days(end, 1)), getdate(add_years(end, 1))
		if start < january:  # a list long out of date: the years gone are of no use to anybody
			start, end = january, datetime.date(january.year, 12, 31)
		first = first or start
		public = {}
		if country == "CH":
			for year in range(start.year, end.year + 1):
				public.update(
					{day: name for day, name in legal_holidays(canton, year).items() if name not in worked}
				)
		day = start
		while day <= end:
			if day not in listed and day in public:
				doc.append("holidays", {"holiday_date": day, "description": public[day], "weekly_off": 0})
				added_public += 1
			elif day not in listed and day.weekday() in weekly:
				label = _(WEEKDAYS[day.weekday()], lang=language)
				doc.append("holidays", {"holiday_date": day, "description": label, "weekly_off": 1})
				added_weekly += 1
			day += datetime.timedelta(days=1)
	doc.to_date = end
	doc.flags.ignore_permissions = True
	doc.save()
	doc.add_comment("Info", _what_was_added(first, end, added_weekly, added_public, country, canton))
	return {"holiday_list": doc.name, "to_date": end, "weekly": added_weekly, "public": added_public}


def extend_holiday_lists_in_use():
	"""Daily: every Holiday List somebody is planned against reaches MONTHS_AHEAD (extend_holiday_list)."""
	until = reach()
	for name in lists_to_extend(until):
		try:
			extend_holiday_list(name, until)
			frappe.db.commit()
		except Exception:
			frappe.db.rollback()
			frappe.log_error("Holiday lists: next year not added", f"{name}\n{frappe.get_traceback()}")


# //// Neoffice — 16: the file of an employee and the one of a company still show the field, and still let a person choose a
# //// list there. hrms no longer reads it: without this, the choice changed nothing and nobody was told.
def follow_the_chosen_holiday_list(doc, method=None):
	"""Employee and Company on_update: the list chosen on the file is the one hrms reads. Nothing on Frappe 15."""
	field = "holiday_list" if doc.doctype == "Employee" else "default_holiday_list"
	if not doc.has_value_changed(field) or not frappe.db.exists("DocType", "Holiday List Assignment"):
		return
	replace_the_assignment(doc.doctype, doc.name, doc.get(field))


def replace_the_assignment(applicable_for, assigned_to, chosen):
	"""``chosen`` is from now on the list hrms reads for this employee or company; none: the company's, or no list."""
	if not frappe.db.exists("DocType", "Holiday List Assignment"):
		return
	start = frappe.db.get_value("Holiday List", chosen, "from_date") if chosen else None
	# An assignment that already runs and starts later than this list would still win; one of a year to come stays.
	running = [["assigned_to", "=", assigned_to], ["docstatus", "=", 1], ["from_date", "<=", getdate()]]
	if start:
		running.append(["from_date", ">=", start])
	for row in frappe.get_all("Holiday List Assignment", filters=running, fields=["name", "holiday_list"]):
		if row.holiday_list != chosen:
			previous = frappe.get_doc("Holiday List Assignment", row.name)
			previous.flags.ignore_permissions = True
			previous.cancel()
	assign_holiday_list(applicable_for, assigned_to, chosen)
