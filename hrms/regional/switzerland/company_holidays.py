# //// Neoffice — added file (no upstream equivalent): the public holidays of a company, read and written by the page
# //// « Working hours and public holidays » (neoffice_theme, /app/staff-hours), with or without the payroll.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The public holidays of a company: its cantons, the days it closes, and the employees of some of these cantons only.

The holidays were chosen in the fourth step of the payroll's setup, and nowhere else: a company without the payroll typed its
Holiday List by hand (asked on 30.12.2026). `public_holidays` writes the list; this module says what the page shows of it and
takes the choice back.

A canton is the company's, not a person's: everybody follows all of them, and a day two cantons share is there once. A company
whose people work in one canton or the other says it on the record of the employee (`choose_cantons`): they follow a list made
from the company's - its choices, its own closing days, its weekly rest -, with the days of their cantons only. Nothing is set
twice: whatever changes on the company's list is written on theirs.

- `read(company, year)`: the company's list and who follows some of its cantons only. A day is « legal » (of a canton), « local »
  (observed in a part of it) or « own » (typed by hand).
- `save(company, cantons, …)`: the company's list, for the three years the page shows.

A person who changes list follows the new one from today on: the days already past stay as they were counted.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_months, cint, getdate, nowdate

from hrms.regional.switzerland import public_holidays as holidays

# The provider's answer is the same for everybody and does not move: kept a week, and its silence ten minutes
KEPT = 7 * 24 * 3600
SILENT = 600
ASKED = 6
# A day the company closes this near to a public holiday goes with it from one year to the next
BESIDE = 3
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


def _local(cantons, year):
	"""({date: {name: [cantons]}} observed in a part of a canton, whether the provider answered)."""
	entries = _entries(year)
	if entries is None:
		return {}, False
	return _by_day(cantons, lambda one: holidays.local_holidays(one, year, entries=entries)), True


def _legal(cantons, year):
	return _by_day(cantons, lambda one: holidays.every_legal_holiday(one, year))


def _by_day(cantons, read_):
	"""{date: {name: [the cantons that call it so]}}: a day two cantons share is one day."""
	out = {}
	for canton in cantons:
		for day, name in read_(canton).items():
			out.setdefault(day, {}).setdefault(name, []).append(canton)
	return out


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


def cantons_of(company, doc=None):
	"""The cantons of a list, else the one the company's payroll or address says."""
	followed = holidays.cantons_followed(doc)
	if followed:
		return followed
	if doc:
		country, canton = holidays.canton_of(doc)
		if country == "CH" and canton:
			return [canton]
	said = holidays._payroll_canton(company) or holidays._address_canton(company)
	return [said] if said else []


def choices_of(doc, company, cantons):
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
	off, on = set(), set()
	for canton in cantons:
		off |= holidays._worked_holidays(doc, canton)
	for year in range(getdate(doc.from_date).year, getdate(doc.to_date).year + 1):
		on.update(name for day, names in _local(cantons, year)[0].items() if day in listed for name in names)
	return {"legal_off": sorted(off), "local_on": sorted(on)}


def _described(company, year, name=None):
	"""The company's list as the page draws it; without a list, what it would be: the legal holidays of its canton."""
	doc = frappe.get_doc("Holiday List", name) if name else None
	cantons = cantons_of(company, doc)
	out = {
		"name": name,
		"cantons": cantons,
		"weekly": sorted(holidays.weekly_days(doc)) if doc else [5, 6],
		"days": [],
		"provider_read": True,
	}
	choices = choices_of(doc, company, cantons) if doc and cantons else {}
	out.update(days_of(cantons, year, choices))
	if doc:
		out["days"] = sorted(out["days"] + _own_days(doc, year, cantons), key=lambda row: row["date"])
		out["last_year"] = _again(doc, year, cantons, out["weekly"])
	return out


def days_of(cantons, year, choices=None):
	"""{days, provider_read}: every day of the year these cantons or a part of them close, on or off, each once.

	`names`: what the cantons call it, usually the same; `cantons`: those that close it once it is on; `local_too`: a legal day
	of one canton, chosen for the part of another that observes it."""
	choices = holidays._choices(choices)
	legal = _legal(cantons, year)
	local, read_ = _local(cantons, year)
	rows = []
	for day in sorted({*legal, *local}):
		names = legal.get(day) or {}
		partly = local.get(day) or {}
		chosen = {name: where for name, where in partly.items() if name in choices["local_on"]}
		kind = "legal" if names else "local"
		on = bool(chosen) or any(name not in choices["legal_off"] for name in names)
		where = [*names.values(), *(chosen if names else partly).values()]
		rows.append(
			{
				"date": str(day),
				"name": next(iter(names or partly)),
				"names": list(names or partly),
				"kind": kind,
				"on": int(on),
				"cantons": [one for one in cantons if any(one in some for some in where)],
				"local_too": list(chosen) if names else [],
			}
		)
	return {"days": rows, "provider_read": read_}


def _own_days(doc, year, cantons):
	"""The days of the year the company added: those of no canton, and no weekly rest."""
	known = {*_legal(cantons, year), *_local(cantons, year)[0]}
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


def _again(doc, year, cantons, weekly):
	"""The company's own days of the year before, where they fall this year: a bridge stays beside its public holiday, the day after
	Ascension or the eve of Christmas, any other keeps its date. Those of a weekly rest or of a canton are left out."""
	before, now = _legal(cantons, year - 1), _legal(cantons, year)
	at = {name: day for day, names in now.items() for name in names}
	found = {}
	for row in _own_days(doc, year - 1, cantons):
		day = getdate(row["date"])
		beside = sorted(
			(abs((day - known).days), known) for known in before if abs((day - known).days) <= BESIDE
		)
		moved = None
		for _far, known in beside:
			anchor = next((at[name] for name in before[known] if name in at), None)
			if anchor:
				moved = anchor + (day - known)
				break
		moved = moved or getdate(add_months(day, 12))
		if moved.year == year and moved not in now and moved.weekday() not in weekly:
			found.setdefault(str(moved), row["name"])
	return [{"date": day, "name": name} for day, name in sorted(found.items())]


# ─────────────────────────── what the page calls ───────────────────────────


@frappe.whitelist()
def read(company: str, year: int | str | None = None):
	_may(company)
	year = _year(year)
	return {
		"year": year,
		"years": _years(),
		"cantons": [{"code": code, "name": name} for code, name in cantons().items()],
		"list": _described(company, year, company_list(company)),
		"people": _people_apart(company),
		"may_write": bool(frappe.has_permission("Holiday List", "write")),
	}


def _people_apart(company):
	"""Who does not follow every canton of the company: [{name, label, cantons, list}]."""
	return [
		{
			"name": employee,
			"label": frappe.db.get_value("Employee", employee, "employee_name") or employee,
			"cantons": followed,
			"list": name,
		}
		for name, people in _people_by_list(company).items()
		for followed in [holidays.cantons_followed(frappe.get_doc("Holiday List", name))]
		for employee in people
	]


@frappe.whitelist()
def preview(
	company: str, cantons: str | list, year: int | str | None = None, choices: str | dict | None = None
):
	"""The days of these cantons, with what is ticked on the page, before anything is saved."""
	_may(company)
	return days_of(_checked_cantons(cantons), _year(year), frappe.parse_json(choices) if choices else None)


@frappe.whitelist(methods=["POST"])
def save(
	company: str,
	cantons: str | list,
	choices: str | dict | None = None,
	own_days: str | list | None = None,
	weekly: str | list | None = None,
	year: int | str | None = None,
):
	"""Write the company's list for the years the page shows, and those made from it."""
	_may(company, "write")
	cantons, year = _checked_cantons(cantons), _year(year)
	choices = holidays._choices(frappe.parse_json(choices) if choices else None)
	choices = {key: choices[key] for key in ("legal_off", "local_on")}
	weekly = {cint(one) for one in frappe.parse_json(weekly)} if weekly else None
	if weekly and not weekly <= set(range(7)):
		frappe.throw(_("Unknown day of the week."))
	own_days = _checked(frappe.parse_json(own_days) if own_days else [], year)
	apart = _people_by_list(company)
	name = before = company_list(company)
	if name:
		choices = _with_those_not_shown(choices, frappe.get_doc("Holiday List", name), company, cantons, year)
	if not name or frappe.db.exists("Company", {"default_holiday_list": name, "name": ["!=", company]}):
		# a list two companies share is not changed for the other one; its cantons may change, its name does not say them
		name = _free_name(_("Public holidays — {0}").format(company))
	_write(name, cantons, choices, own_days, weekly, year)
	previous = frappe.db.get_value("Company", company, "default_holiday_list")
	config = _config_of(company)
	if config:
		frappe.db.set_value(
			CONFIG,
			config,
			{
				"holiday_list": name,
				"holiday_choices": frappe.db.get_value("Holiday List", name, holidays.CHOICES),
			},
		)
	holidays.follow_as_a_company(company, name, previous)
	_follow_the_company(company, name, before, cantons, apart)
	return read(company, year)


def _with_those_not_shown(choices, doc, company, cantons, year):
	"""A holiday some years do not have (2 January in Neuchâtel, 26 December) keeps what was said of it another year."""
	kept = choices_of(doc, company, holidays.cantons_followed(doc) or cantons)
	every = list(dict.fromkeys([*holidays.cantons_followed(doc), *cantons]))
	shown = {name for day in days_of(every, year)["days"] for name in [*day["names"], *day["local_too"]]}
	shown.update(name for names in _local(every, year)[0].values() for name in names)
	return {
		key: [*choices[key], *(name for name in kept[key] if name not in shown and name not in choices[key])]
		for key in choices
	}


def _write(name, cantons, choices, own_days, weekly, year):
	"""The list for the years the page shows, then the company's own days of the year shown."""
	if frappe.db.exists("Holiday List", name) and weekly is None:
		weekly = holidays.weekly_days(frappe.get_doc("Holiday List", name)) or None
	before = _own_dates(name, year)
	holidays.sync_holiday_list(name, cantons, _years(), choices, weekly=weekly, answers=_answers())
	doc = frappe.get_doc("Holiday List", name)
	# Of the days typed by hand that year, those sent replace those there. A day of an earlier canton the provider could not
	# tell apart is one of them.
	_put_own_days(doc, year, cantons, own_days, before)


def _own_dates(name, year):
	"""The dates the company had added, read with the cantons the list follows now, before it changes them."""
	if not frappe.db.exists("Holiday List", name):
		return set()
	doc = frappe.get_doc("Holiday List", name)
	return {row["date"] for row in _own_days(doc, year, holidays.cantons_followed(doc))}


def _put_own_days(doc, year, cantons, own_days, before=()):
	gone = {row["date"] for row in _own_days(doc, year, cantons)} | {
		day for day in before if day not in {str(known) for known in _legal(cantons, year)}
	}
	kept = [row for row in doc.holidays if cint(row.weekly_off) or str(row.holiday_date) not in gone]
	taken = {str(row.holiday_date) for row in kept}
	doc.set("holidays", kept)
	for day, label in own_days.items():
		if day not in taken:
			doc.append(
				"holidays", {"holiday_date": day, "description": label, "weekly_off": 0, "ch_company_day": 1}
			)
	doc.flags.ignore_permissions = True
	doc.save()


# ─────────────────────────── an employee of some of the cantons only ───────────────────────────


def cantons_of_employee(employee, company):
	"""What the record of an employee shows, or None where there is nothing to choose: the cantons of the company, those the
	employee follows, and whether the reader may change them."""
	usual = company_list(company)
	of_company = holidays.cantons_followed(frappe.get_doc("Holiday List", usual)) if usual else []
	if len(of_company) < 2:
		return None
	names = cantons()
	followed = _list_followed(employee, usual)
	own = [] if followed == usual else holidays.cantons_followed(frappe.get_doc("Holiday List", followed))
	return {
		"cantons": [{"code": one, "name": names.get(one, one)} for one in of_company],
		"followed": of_company if followed == usual else own,
		"may_write": _may_choose(employee),
	}


def _list_followed(employee, usual):
	from hrms.utils.holiday_list import get_assigned_holiday_list

	return get_assigned_holiday_list(employee) or usual


def _may_choose(employee):
	return bool(
		set(frappe.get_roles()) & {"HR Manager", "Admin", "System Manager"}
		and frappe.has_permission("Holiday List", "write")
		and frappe.has_permission("Employee", "write", doc=employee)
	)


@frappe.whitelist(methods=["POST"])
def choose_cantons(employee: str, cantons: str | list):
	"""The employee follows these cantons of the company, from today on; all of them: the company's own list."""
	company = frappe.db.get_value("Employee", employee, "company")
	if not company or not _may_choose(employee):
		frappe.throw(_("You may not change the public holidays of this employee."), frappe.PermissionError)
	usual = company_list(company)
	of_company = holidays.cantons_followed(frappe.get_doc("Holiday List", usual)) if usual else []
	wanted = _checked_cantons(cantons)
	if not set(wanted) <= set(of_company):
		frappe.throw(_("Add this canton to the company first, on the page of the public holidays."))
	name = _list_for(company, usual, [one for one in of_company if one in wanted])
	if name != _list_followed(employee, usual):
		follow_from_today(employee, name)
	return cantons_of_employee(employee, company)


def _list_for(company, usual, cantons):
	"""The list of these cantons of the company, written now; the company's own when they are all there."""
	doc = frappe.get_doc("Holiday List", usual)
	if set(cantons) == set(holidays.cantons_followed(doc)):
		return usual
	name = next(
		(
			row.name
			for row in frappe.get_all(
				"Holiday List",
				{holidays.CHOICES: ["is", "set"]},
				["name", "country", "subdivision", holidays.CHOICES],
			)
			if holidays._choices(row[holidays.CHOICES]).get("of") == usual
			and set(holidays.cantons_followed(row)) == set(cantons)
		),
		None,
	) or _free_name(holidays.holiday_list_name(company, ", ".join(cantons)))
	_write_from(doc, name, cantons)
	return name


def _write_from(usual, name, cantons):
	"""A list made from the company's: its choices, its weekly rest and its own closing days, with the days of these cantons."""
	of_company = holidays.cantons_followed(usual)
	choices = {**holidays._choices(usual.get(holidays.CHOICES)), "of": usual.name}
	weekly = holidays.weekly_days(usual) or None
	holidays.sync_holiday_list(name, cantons, _years(), choices, weekly=weekly, answers=_answers())
	doc = frappe.get_doc("Holiday List", name)
	for year in _years():
		_put_own_days(
			doc, year, cantons, {row["date"]: row["name"] for row in _own_days(usual, year, of_company)}
		)


def _follow_the_company(company, usual, before, cantons, apart):
	"""After the company's list is written (`before`: the one it had): each list made from it says the same, and nobody follows a
	canton that left."""
	for name, people in apart.items():
		doc = frappe.get_doc("Holiday List", name)
		if holidays._choices(doc.get(holidays.CHOICES)).get("of") not in (usual, before or usual):
			continue  # typed by hand, or of another company: not ours to change
		followed = [one for one in cantons if one in holidays.cantons_followed(doc)]
		wanted = _list_for(company, usual, followed or cantons)
		if wanted != name:
			for employee in people:
				follow_from_today(employee, wanted)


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
	return [this_year, this_year + 1, this_year + 2]


def _year(value):
	"""The year asked, one of those the page shows: this one by default, the next in the last two months."""
	years = _years()
	asked = cint(value) or (years[1] if getdate(nowdate()).month >= 11 else years[0])
	return min(max(asked, years[0]), years[-1])


def _answers():
	"""The provider's answers for the years written, as this module keeps them."""
	return {year: _entries(year) for year in _years()}


def _checked_cantons(value):
	"""One canton or several, as a list of codes, each once."""
	value = frappe.parse_json(value) if isinstance(value, str) and value.startswith("[") else value
	found = [str(one).strip().upper() for one in ([value] if isinstance(value, str) else value or [])]
	if not found or not set(found) <= set(cantons()):
		frappe.throw(_("Choose the canton."))
	return list(dict.fromkeys(found))


def _checked(rows, year):
	"""{« 2027-12-24 »: « Christmas Eve »} of the company's own closing days, all of the year shown."""
	out = {}
	for row in rows:
		day = getdate(row.get("date"))
		if not day or day.year != year:
			frappe.throw(_("A closing day is a day of {0}.").format(year))
		out[str(day)] = (row.get("name") or "").strip()[:140] or _("Closed", lang=holidays._language())
	return out


def _free_name(base):
	name, number = base, 2
	while frappe.db.exists("Holiday List", name):
		name, number = f"{base} ({number})", number + 1
	return name
