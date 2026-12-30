# //// Neoffice — added file (no upstream equivalent): the public holidays of a company, read and written by the page
# //// « Working hours and public holidays » (neoffice_theme, /app/staff-hours), with or without the payroll.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The public holidays of a company: its canton, the days it closes, and the people who follow another canton.

The holidays were chosen in the fourth step of the payroll's setup, and nowhere else: a company without the payroll typed its
Holiday List by hand (asked on 30.12.2026). `public_holidays` writes the list; this module says what the page shows of it and
takes the choice back:

- `read(company, year)`: the company's list, then the other lists its people follow. Each: its canton, the weekly days off, the
  people, and the days of the year, « legal » (the canton's), « local » (observed in a part of it) or « own » (typed by hand).
- `save(company, canton, …)`: the company's list, or the one of a few people (`people`), for this year and the next.

A person who changes canton follows the new list from today on: the days already past stay as they were counted.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint, getdate, nowdate

from hrms.regional.switzerland import public_holidays as holidays

# The provider's answer is the same for everybody and does not move: kept a week, and its silence ten minutes
KEPT = 7 * 24 * 3600
SILENT = 600
ASKED = 6
CONFIG = "Swiss Social Insurance Config"


def cantons():
	"""{code: name} in the reader's language."""
	names = {
		"AG": _("Aargau", context="Canton"),
		"AI": _("Appenzell Innerrhoden", context="Canton"),
		"AR": _("Appenzell Ausserrhoden", context="Canton"),
		"BE": _("Bern", context="Canton"),
		"BL": _("Basel-Landschaft", context="Canton"),
		"BS": _("Basel-Stadt", context="Canton"),
		"FR": _("Fribourg", context="Canton"),
		"GE": _("Geneva", context="Canton"),
		"GL": _("Glarus", context="Canton"),
		"GR": _("Grisons", context="Canton"),
		"JU": _("Jura", context="Canton"),
		"LU": _("Lucerne", context="Canton"),
		"NE": _("Neuchâtel", context="Canton"),
		"NW": _("Nidwalden", context="Canton"),
		"OW": _("Obwalden", context="Canton"),
		"SG": _("St. Gallen", context="Canton"),
		"SH": _("Schaffhausen", context="Canton"),
		"SO": _("Solothurn", context="Canton"),
		"SZ": _("Schwyz", context="Canton"),
		"TG": _("Thurgau", context="Canton"),
		"TI": _("Ticino", context="Canton"),
		"UR": _("Uri", context="Canton"),
		"VD": _("Vaud", context="Canton"),
		"VS": _("Valais", context="Canton"),
		"ZG": _("Zug", context="Canton"),
		"ZH": _("Zurich", context="Canton"),
	}
	return dict(sorted(names.items(), key=lambda pair: pair[1]))


def _may(company, right="read"):
	# An employee reads their own list of holidays, not who follows which one
	frappe.only_for(("HR Manager", "HR User", "Admin", "System Manager"))
	frappe.has_permission("Holiday List", right, throw=True)
	frappe.has_permission("Company", "read", doc=company, throw=True)


def _entries(year):
	"""openholidaysapi.org's answer for a year, kept. An empty answer when it is silent: the page says so and goes on."""
	language = holidays._language().upper()
	key = f"ch_open_holidays|{year}|{language}"
	kept = frappe.cache.get_value(key)
	if kept is None:
		found = holidays._provider_entries(year, language, timeout=ASKED)
		kept = json.dumps(found) if found is not None else "silent"
		frappe.cache.set_value(key, kept, expires_in_sec=KEPT if found is not None else SILENT)
	return None if kept == "silent" else json.loads(kept)


def _local(canton, year):
	"""({date: name} observed in a part of the canton, whether the provider answered)."""
	entries = _entries(year)
	if entries is None:
		return {}, False
	return holidays.local_holidays(canton, year, entries=entries), True


# ─────────────────────────── the lists ───────────────────────────


def _config_of(company):
	if not frappe.db.table_exists(CONFIG):
		return None
	from hrms.regional.switzerland.company_setup import _default_config

	return _default_config(company)


def company_list(company):
	"""The Holiday List the company follows: hrms' assignment, else the one of its file, else the payroll's."""
	from hrms.utils.holiday_list import get_assigned_holiday_list

	config = _config_of(company)
	name = (
		get_assigned_holiday_list(company)
		or frappe.db.get_value("Company", company, "default_holiday_list")
		or (frappe.db.get_value(CONFIG, config, "holiday_list") if config else None)
	)
	return name if name and frappe.db.exists("Holiday List", name) else None


def _people_by_list(company):
	"""{list: [employee]} of the active people whose own list is not their company's."""
	from hrms.utils.holiday_list import get_holiday_list_assignments, resolve_holiday_list_assignment

	usual = company_list(company)
	people = frappe.get_all(
		"Employee", {"company": company, "status": "Active"}, pluck="name", order_by="employee_name"
	)
	assigned = get_holiday_list_assignments(people)
	out = {}
	for employee in people:
		own = resolve_holiday_list_assignment(assigned.get(employee, []), [], getdate())
		if own and own.holiday_list != usual:
			out.setdefault(own.holiday_list, []).append(employee)
	return out


def canton_followed(company, doc=None):
	"""The canton of a list, else the one the company's payroll or address says."""
	if doc:
		country, canton = holidays.canton_of(doc)
		if country == "CH" and canton:
			return canton
	return holidays._payroll_canton(company) or holidays._address_canton(company)


def choices_of(doc, company, canton):
	"""The choice a list was written with; for a list typed by hand, what its rows say: the legal holidays it leaves open, the
	local ones it closes."""
	kept = doc.get(holidays.CHOICES)
	if not kept:
		config = _config_of(company)
		row = (
			frappe.db.get_value(CONFIG, config, ["holiday_list", "holiday_choices"], as_dict=True)
			if config
			else None
		)
		kept = row.holiday_choices if row and row.holiday_list == doc.name else None
	if kept:
		return holidays._choices(kept)
	listed = {getdate(row.holiday_date) for row in doc.holidays}
	on = set()
	for year in range(getdate(doc.from_date).year, getdate(doc.to_date).year + 1):
		on.update(name for day, name in _local(canton, year)[0].items() if day in listed)
	return {"legal_off": sorted(holidays._worked_holidays(doc, canton)), "local_on": sorted(on)}


def _described(company, year, name=None, people=None):
	"""One list as the page draws it; without a list, what it would be: the canton's legal holidays."""
	doc = frappe.get_doc("Holiday List", name) if name else None
	canton = canton_followed(company, doc)
	out = {
		"name": name,
		"usual": people is None,
		"canton": canton,
		"people": people or [],
		"weekly": sorted(holidays.weekly_days(doc)) if doc else [5, 6],
		"until": str(doc.to_date) if doc else None,
		"days": [],
		"provider_read": True,
	}
	if canton:
		choices = choices_of(doc, company, canton) if doc else {"legal_off": [], "local_on": []}
		out.update(days_of(canton, year, choices, doc))
	elif doc:
		out["days"] = _own_days(doc, year, set())
	return out


def days_of(canton, year, choices, doc=None):
	"""{days, provider_read}: every day of the year the canton or a part of it closes, on or off, and the company's own."""
	choices = holidays._choices(choices)
	legal = holidays.every_legal_holiday(canton, year)
	local, read_ = _local(canton, year)
	rows = [
		{"date": str(day), "name": name, "kind": "legal", "on": int(name not in choices["legal_off"])}
		for day, name in legal.items()
	]
	rows += [
		{"date": str(day), "name": name, "kind": "local", "on": int(name in choices["local_on"])}
		for day, name in local.items()
		if day not in legal
	]
	if doc:
		rows += _own_days(doc, year, set(legal) | set(local))
	return {"days": sorted(rows, key=lambda row: row["date"]), "provider_read": read_}


def _own_days(doc, year, known):
	return [
		{
			"date": str(row.holiday_date),
			"name": frappe.utils.strip_html(row.description or ""),
			"kind": "own",
			"on": 1,
		}
		for row in doc.holidays
		if getdate(row.holiday_date).year == year
		and not cint(row.weekly_off)
		and getdate(row.holiday_date) not in known
	]


# ─────────────────────────── what the page calls ───────────────────────────


@frappe.whitelist()
def read(company: str, year: int | str | None = None):
	_may(company)
	year = _year(year)
	usual = _described(company, year, company_list(company))
	others = [
		_described(company, year, name, [_person(one) for one in people])
		for name, people in _people_by_list(company).items()
	]
	return {
		"year": year,
		"years": _years(),
		"cantons": [{"code": code, "name": name} for code, name in cantons().items()],
		"lists": [usual, *others],
		"may_write": bool(frappe.has_permission("Holiday List", "write")),
	}


@frappe.whitelist()
def preview(company: str, canton: str, year: int | str | None = None, holiday_list: str | None = None):
	"""The days of another canton, as they would be: every legal one on, the company's own kept."""
	_may(company)
	doc = frappe.get_doc("Holiday List", holiday_list) if holiday_list else None
	if doc and _canton(canton) != canton_followed(company, doc):
		return _without_the_former_canton(doc, company, canton, _year(year))
	choices = choices_of(doc, company, canton) if doc else {}
	return days_of(canton, _year(year), choices, doc)


@frappe.whitelist(methods=["POST"])
def save(
	company: str,
	canton: str,
	choices: str | dict | None = None,
	own_days: str | list | None = None,
	weekly: str | list | None = None,
	year: int | str | None = None,
	holiday_list: str | None = None,
	people: str | list | None = None,
):
	"""Write the company's list, or with `people` the one of these employees, for this year and the next."""
	_may(company, "write")
	canton, year = _canton(canton), _year(year)
	choices = holidays._choices(frappe.parse_json(choices) if choices else None)
	weekly = {cint(one) for one in frappe.parse_json(weekly)} if weekly else None
	if weekly and not weekly <= set(range(7)):
		frappe.throw(_("Unknown day of the week."))
	own_days = _checked(frappe.parse_json(own_days) if own_days else [], year)
	people = frappe.parse_json(people) if people else None
	if people is None:
		return _save_usual(company, canton, choices, own_days, weekly, year)
	return _save_for(people, company, canton, choices, own_days, weekly, year, holiday_list)


@frappe.whitelist(methods=["POST"])
def back_to_usual(company: str, holiday_list: str):
	"""The people of a list follow the company's again."""
	_may(company, "write")
	usual = company_list(company)
	if not usual:
		frappe.throw(_("Set the public holidays of the company first."))
	for employee in _people_by_list(company).get(holiday_list, []):
		follow_from_today(employee, usual)
	return read(company)


def _save_usual(company, canton, choices, own_days, weekly, year):
	name = company_list(company)
	if not name or frappe.db.exists("Company", {"default_holiday_list": name, "name": ["!=", company]}):
		name = _free_name(company, canton)  # a list two companies share is not changed for the other one
	_write(name, canton, choices, own_days, weekly, year)
	previous = frappe.db.get_value("Company", company, "default_holiday_list")
	config = _config_of(company)
	if config:
		frappe.db.set_value(
			CONFIG, config, {"holiday_list": name, "holiday_choices": json.dumps(holidays._choices(choices))}
		)
	holidays.follow_as_a_company(company, name, previous)
	return read(company, year)


def _save_for(people, company, canton, choices, own_days, weekly, year, holiday_list):
	usual = company_list(company)
	if not usual:
		frappe.throw(_("Set the public holidays of the company first."))
	if not people:
		frappe.throw(_("Choose who follows these public holidays."))
	known = set(frappe.get_all("Employee", {"name": ["in", people], "company": company}, pluck="name"))
	if known != set(people):
		frappe.throw(_("Choose employees of {0}.").format(company))
	before = _people_by_list(company).get(holiday_list, []) if holiday_list else []
	if holiday_list and (holiday_list == usual or not before):
		frappe.throw(_("This list is no longer followed: reload the page."))
	name = holiday_list or _free_name(company, canton)
	_write(name, canton, choices, own_days, weekly, year)
	for employee in people:
		if employee not in before:
			follow_from_today(employee, name)
	for employee in set(before) - set(people):
		follow_from_today(employee, usual)
	return read(company, year)


def _write(name, canton, choices, own_days, weekly, year):
	"""The list for this year and the next, then the company's own days of the year shown."""
	this_year = getdate(nowdate()).year
	if frappe.db.exists("Holiday List", name) and weekly is None:
		weekly = holidays.weekly_days(frappe.get_doc("Holiday List", name)) or None
	holidays.sync_holiday_list(name, canton, [this_year, this_year + 1], choices, weekly=weekly)
	doc = frappe.get_doc("Holiday List", name)
	local, _read = _local(canton, year)
	known = set(holidays.every_legal_holiday(canton, year)) | set(local)
	# Of the days typed by hand that year, those sent replace those there. A day of an earlier canton the provider could not
	# tell apart is one of them.
	own = {row["date"] for row in _own_days(doc, year, known)}
	taken = {str(row.holiday_date) for row in doc.holidays if str(row.holiday_date) not in own}
	kept = [row for row in doc.holidays if str(row.holiday_date) not in own]
	doc.set("holidays", kept)
	for day, label in own_days.items():
		if day not in taken:
			doc.append("holidays", {"holiday_date": day, "description": label, "weekly_off": 0})
	doc.flags.ignore_permissions = True
	doc.save()


def _without_the_former_canton(doc, company, canton, year):
	"""What a change of canton shows: the days of the former one go, the company's own stay."""
	former = canton_followed(company, doc)
	gone = set()
	if former:
		gone = set(holidays.every_legal_holiday(former, year)) | set(_local(former, year)[0])
	shown = days_of(canton, year, {}, doc)
	shown["days"] = [row for row in shown["days"] if row["kind"] != "own" or getdate(row["date"]) not in gone]
	return shown


def follow_from_today(employee, name):
	"""`name` is the list of this employee from today on; what was counted before does not move."""
	frappe.db.set_value("Employee", employee, "holiday_list", name)
	today = getdate(nowdate())
	for row in frappe.get_all(
		"Holiday List Assignment",
		{"assigned_to": employee, "docstatus": 1, "from_date": [">=", today]},
		pluck="name",
	):
		later = frappe.get_doc("Holiday List Assignment", row)
		later.flags.ignore_permissions = True
		later.cancel()
	assignment = frappe.new_doc("Holiday List Assignment")
	assignment.update(
		{
			"applicable_for": "Employee",
			"assigned_to": employee,
			"employee_company": frappe.db.get_value("Employee", employee, "company"),
			"holiday_list": name,
			"from_date": today,
		}
	)
	# Whoever may write the list was checked; an assignment has rights of its own
	assignment.flags.ignore_permissions = True
	assignment.insert()
	assignment.submit()


# ─────────────────────────── small things ───────────────────────────


def _years():
	this_year = getdate(nowdate()).year
	return [this_year, this_year + 1]


def _year(value):
	"""The year asked, one of the two the lists hold: this one by default, the next in the last two months."""
	years = _years()
	asked = cint(value) or (years[1] if getdate(nowdate()).month >= 11 else years[0])
	return min(max(asked, years[0]), years[1])


def _canton(value):
	value = (value or "").strip().upper()
	if value not in cantons():
		frappe.throw(_("Choose the canton."))
	return value


def _checked(rows, year):
	"""{« 2027-12-24 »: « Christmas Eve »} of the company's own closing days, all of the year shown."""
	out = {}
	for row in rows:
		day = getdate(row.get("date"))
		if not day or day.year != year:
			frappe.throw(_("A closing day is a day of {0}.").format(year))
		out[str(day)] = (row.get("name") or "").strip()[:140] or _("Closed", lang=holidays._language())
	return out


def _free_name(company, canton):
	name = base = holidays.holiday_list_name(company, canton)
	number = 2
	while frappe.db.exists("Holiday List", name):
		name, number = f"{base} ({number})", number + 1
	return name


def _person(employee):
	return {
		"name": employee,
		"label": frappe.db.get_value("Employee", employee, "employee_name") or employee,
	}
