# //// Neoffice — added file (no upstream equivalent): the company's own hours: what its leeway and its hours over become, and the
# //// supplements it pays, each a setting (asked on 30.12.2026).
"""The hours of a company that counts by its work schedules.

Its choices are a Labour Agreement of kind « Company rules » (`template` = KEY), so that the weeks, the balances, the statements and the
pay read them as they read a collective agreement. Whoever saves them confirms them: every line carries the person, the moment and its
source, the law's article where the law sets a least rate. Nobody tied to another agreement is touched: a collective agreement has its
own rates.

Every rate is a figure the company changes. `LAW` is what the Swiss law asks for at least, shown beside each one and proposed to a company
that never chose: 25 % for an hour over (CO 321c), 50 % for a Sunday (LTr 19) and for a public holiday, treated as one (LTr 20a), 25 % at
night (LTr 17b). The law sets no supplement for an evening or a Saturday: a company that pays one adds a line.

A company that stops counting loses nothing: its choices, its people's weeks and their balances stay, and the days until it begins again
are a pause (agreement.py, `Counting`), they owe nothing and bring nothing.
"""

import datetime
import json
import re

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, get_first_day, getdate

from hrms.hr.working_time import rules
from hrms.hr.working_time.agreement import (
	CONFIRMED,
	DOCTYPE,
	EMPLOYEE_FIELD,
	Counting,
	counting_of,
	rules_of,
)

KEY = "company_schedule"
NOT_COUNTED = "hours_not_counted"
WEEK = "Working Time Week"
KEPT_BACK = 53  # weeks counted again at most, when the hours are counted from an earlier day

CO = ("Code des obligations (RS 220)", "https://www.fedlex.admin.ch/eli/cc/27/317_321_377/fr")
LTR = ("Loi sur le travail (RS 822.11)", "https://www.fedlex.admin.ch/eli/cc/1966/57_57_57/fr")
SUNDAY, HOLIDAY, NIGHT, OTHER = "sunday", "public_holiday", "night", "other"
WHOLE_DAY = (
	"23:00"  # the Sunday of the law begins on the Saturday at 23:00 (LTr 18), a public holiday on its eve
)
LAW = {
	"overtime": {"percent": 25, "source": CO, "article": "art. 321c al. 3"},
	SUNDAY: {"percent": 50, "source": LTR, "article": "art. 19 al. 3"},
	HOLIDAY: {"percent": 50, "source": LTR, "article": "art. 19 al. 3, art. 20a al. 1"},
	NIGHT: {"percent": 25, "source": LTR, "article": "art. 17b al. 1"},
}
# The most hours a week the law allows, and the hours above them it allows in a year (LTr 9 and 12)
MOST_A_WEEK = {45: 170, 50: 140}
_TIME = re.compile(r"^([01]\d|2[0-4]):[0-5]\d$")


def proposed() -> dict:
	"""What a company that never chose is shown: the least the law asks for."""
	return {
		"on": 0,
		"since": str(_nearest_month(getdate())),
		"leeway": rules.COMPENSATED,
		"overtime": rules.COMPENSATED,
		"overtime_percent": LAW["overtime"]["percent"],
		"from_minutes": 10,
		"approval": 1,
		"adds_up": 0,
		"weekly_maximum": 50,
		"rates": [
			{"kind": SUNDAY, "label": _("Sunday"), "percent": LAW[SUNDAY]["percent"]},
			{"kind": HOLIDAY, "label": _("Public holiday"), "percent": LAW[HOLIDAY]["percent"]},
			{
				"kind": NIGHT,
				"label": _("Night"),
				"percent": LAW[NIGHT]["percent"],
				"from": "23:00",
				"to": "06:00",
			},
		],
	}


def _nearest_month(day):
	first = get_first_day(day)
	return getdate(get_first_day(day, d_months=1)) if day.day > 15 else getdate(first)


def agreement_of_company(company: str) -> str | None:
	return frappe.db.get_value(DOCTYPE, {"company": company, "template": KEY})


@frappe.whitelist()
def read(company: str) -> dict:
	"""The choices of a company, what the law asks for beside them, and who they count."""
	frappe.has_permission(DOCTYPE, "read", throw=True)
	frappe.has_permission("Company", "read", doc=company, throw=True)
	name = agreement_of_company(company)
	out = proposed()
	if name:
		out.update(_choices(name))
	out.update(
		{
			"company": company,
			"agreement": name,
			"may_write": bool(frappe.has_permission(DOCTYPE, "write")),
			"law": {key: {"percent": one["percent"], "article": _article(one)} for key, one in LAW.items()},
			"stopped": _last_day_counted(counting_of(name)),
			"people": _people(company, name),
			"waiting": len(waiting(company)),
		}
	)
	return out


def _article(one) -> str:
	return f"{'CO' if one['source'] is CO else 'LTr'} {one['article']}"


def _last_day_counted(days: Counting) -> str | None:
	"""The last day a company that stopped counted, None for one that counts and for one that stopped before its first day."""
	if not days.stopped or (days.since and days.stopped <= days.since):
		return None
	return str(add_days(days.stopped, -1))


def _choices(name: str) -> dict:
	kept, days = rules_of(name), counting_of(name)
	return {
		"on": 0 if days.stopped else 1,
		# whoever begins again begins today, unless they say another day
		"since": str(getdate() if days.stopped else days.running_since or ""),
		"leeway": kept.get("tolerance_fate"),
		"overtime": kept.get("overtime_fate"),
		"overtime_percent": flt(kept.get("overtime_supplement_percent")),
		"from_minutes": cint(kept.get("overtime_from_minutes")),
		"approval": cint(kept.get("employer_order_required")),
		"adds_up": cint(kept.get("supplements_cumulate")),
		"weekly_maximum": cint(kept.get("legal_weekly_maximum")),
		"rates": [_as_shown(row) for row in kept.get("time_range_supplements") or []],
	}


def _as_shown(row) -> dict:
	whole = row.get("from") and row.get("from") == row.get("to")
	if row.get("day_type") == "public_holiday":
		kind = HOLIDAY
	elif whole and row.get("weekdays") == [6]:
		kind = SUNDAY
	elif not row.get("weekdays") and (row.get("article") or "").endswith(LAW[NIGHT]["article"]):
		kind = NIGHT
	else:
		kind = OTHER
	return {
		"kind": kind,
		"label": row.get("label"),
		"percent": flt(row.get("percent")),
		"weekdays": (row.get("weekdays") or [*range(1, 8)]) if kind == OTHER else [],
		"from": row.get("from"),
		"to": row.get("to"),
	}


def _as_kept(row) -> dict:
	"""A line of the page as the engine reads it (rules.py, `time_range_supplements`)."""
	row = frappe._dict(row)
	label = (row.label or "").strip()
	if not label:
		frappe.throw(_("Give each supplement a name."))
	percent = _percent(row.percent, label)
	kept = {"label": label, "percent": percent}
	if row.kind in LAW:
		kept["article"] = _article(LAW[row.kind])
	if row.kind in (SUNDAY, HOLIDAY):
		kept.update({"from": WHOLE_DAY, "to": WHOLE_DAY})
		kept.update({"weekdays": [6]} if row.kind == SUNDAY else {"day_type": "public_holiday"})
		return kept
	start, end = str(row.get("from") or "00:00")[:5], str(row.get("to") or "24:00")[:5]
	if not (_TIME.match(start) and _TIME.match(end)) or start == end:
		frappe.throw(_("{0}: give the time it begins and the time it ends.").format(label))
	kept.update({"from": start, "to": end})
	if row.kind == NIGHT:
		return kept
	weekdays = sorted({cint(day) for day in row.weekdays or []})
	if not weekdays or any(day not in range(1, 8) for day in weekdays):
		frappe.throw(_("{0}: choose the days of the week.").format(label))
	return {**kept, "weekdays": weekdays}


def _percent(value, label) -> float:
	percent = flt(value)
	if not 0 <= percent <= 300:
		frappe.throw(_("{0}: a rate is between 0 and 300 %.").format(label))
	return int(percent) if percent == int(percent) else percent


@frappe.whitelist(methods=["POST"])
def save(company: str, choices: str | dict) -> dict:
	"""Keep the choices of a company. The person who saves them confirms them; `on` = 0 stops counting, from today."""
	frappe.has_permission(DOCTYPE, "write", throw=True)
	frappe.has_permission("Company", "read", doc=company, throw=True)
	asked = frappe._dict(frappe.parse_json(choices))
	name = agreement_of_company(company)
	if not cint(asked.on):
		if name:
			_stop(name)
		return read(company)
	doc = frappe.get_doc(DOCTYPE, name) if name else _new(company)
	before = counting_of(name)
	day = getdate(asked.since) if asked.since else before.running_since or _nearest_month(getdate())
	days = counting_from(before, day)
	doc.counts_from, doc.counts_pauses = days.since, _pauses(days)
	_write(doc, _lines(asked))
	doc.save()
	_tie(doc)
	# another first day changes every week between the two; other choices, the weeks of the month that is not paid yet
	since = max(day, getdate(get_first_day(getdate())))
	if days != before:
		since = min(day, before.pauses[-1][0] if before.pauses else before.since or day)
	_count_later(doc.name, since)
	return read(company)


def counting_from(before: Counting, day) -> Counting:
	"""The days that count once the page said that the hours count from `day`: what was counted before a pause stays counted."""
	pauses = list(before.pauses)
	while pauses and day <= pauses[-1][0]:
		pauses.pop()
	if pauses:
		pauses[-1] = (pauses[-1][0], day - datetime.timedelta(days=1))
		return Counting(before.since, tuple(pauses))
	return Counting(min(day, before.since) if before.pauses and before.since else day)


def _pauses(days: Counting) -> str | None:
	if not days.pauses:
		return None
	return json.dumps([[str(first), str(last) if last else None] for first, last in days.pauses])


def _stop(name: str):
	"""From today on nothing counts: whoever was counted keeps their weeks and their balance, the company its choices."""
	days = counting_of(name)
	if not days.stopped:
		stopped = Counting(days.since, (*days.pauses, (getdate(), None)))
		frappe.db.set_value(DOCTYPE, name, "counts_pauses", _pauses(stopped))


def _count_later(agreement, since, employees=None, replan=0):
	frappe.enqueue(
		"hrms.hr.working_time.company.count_again",
		queue="long",
		enqueue_after_commit=True,
		agreement=agreement,
		since=str(since),
		employees=employees,
		replan=replan,
	)


def hours_changed(employees: list, since):
	"""The company says that these people worked their hours of today since an earlier day: their weeks are counted again with them. Called
	by the page of the schedules, once it checked who asks."""
	if not employees or getdate(since) >= getdate():
		return
	followers = {}
	for row in frappe.get_all(
		"Employee",
		filters={"name": ["in", employees], EMPLOYEE_FIELD: ["is", "set"]},
		fields=["name", EMPLOYEE_FIELD],
	):
		followers.setdefault(row.get(EMPLOYEE_FIELD), []).append(row.name)
	for agreement, names in followers.items():
		_count_later(agreement, since, names, replan=1)


def _new(company):
	doc = frappe.new_doc(DOCTYPE)
	title, number = _("Hours of {0}").format(company), 2
	while frappe.db.exists(DOCTYPE, title):
		title, number = f"{_('Hours of {0}').format(company)} ({number})", number + 1
	doc.update(
		{
			"agreement_name": title,
			"kind": "Company rules",
			"company": company,
			"template": KEY,
		}
	)
	return doc


def _lines(asked) -> dict:
	"""{rule: (value, source)} of what the page asked."""
	house = (_("Decision of the company"), "", "")
	overtime = _percent(asked.overtime_percent, _("Hours over"))
	most = cint(asked.weekly_maximum) if cint(asked.weekly_maximum) in MOST_A_WEEK else 50
	for field, allowed in (
		("leeway", (rules.LOST, rules.COMPENSATED, rules.PAID)),
		("overtime", (rules.COMPENSATED, rules.PAID)),
	):
		if asked.get(field) not in allowed:
			frappe.throw(_("Choose what the hours become."))
	least = LAW["overtime"]
	lines = {
		"target": (rules.WORK_SCHEDULE, house),
		"pro_rata": (True, house),
		"tolerance_fate": (asked.leeway, house),
		"overtime_fate": (asked.overtime, house),
		"overtime_from_minutes": (max(cint(asked.from_minutes), 0), house),
		"employer_order_required": (bool(cint(asked.approval)), house),
		"supplements_cumulate": (bool(cint(asked.adds_up)), house),
		"overtime_supplement_percent": (overtime, (least["source"][0], least["article"], least["source"][1])),
		"legal_weekly_maximum": (most, (LTR[0], "art. 9 al. 1", LTR[1])),
		"legal_yearly_overtime_cap": (MOST_A_WEEK[most], (LTR[0], "art. 12 al. 2", LTR[1])),
	}
	rates = [_as_kept(row) for row in asked.rates or []]
	if rates:
		lines["time_range_supplements"] = (rates, (LTR[0], "art. 17b, 18, 19, 20a", LTR[1]))
	return lines


def _write(doc, lines):
	"""Put the lines on the agreement: one that did not change keeps who confirmed it and when; a rule the page does not know stays."""
	kept = []
	for row in doc.rules:
		if row.rule == "time_range_supplements" and row.rule not in lines:
			continue
		if row.rule in lines:
			if row.value != rules.dump(row.rule, lines[row.rule][0]):
				continue
			lines.pop(row.rule)
		kept.append(row)
	doc.set("rules", kept)
	for key, (value, (title, article, url)) in lines.items():
		doc.append(
			"rules",
			{
				"rule": key,
				"value": rules.dump(key, value),
				"state": CONFIRMED,
				"source_title": title,
				"source_article": article,
				"source_url": url,
				"read_on": getdate(),
			},
		)


# ------------------------------------------------------------------------------------------ who is counted


def _tie(doc):
	"""Every active employee of the company who has no agreement and is not left out."""
	for name in frappe.get_all(
		"Employee",
		filters={
			"company": doc.company,
			"status": "Active",
			EMPLOYEE_FIELD: ["is", "not set"],
			NOT_COUNTED: 0,
		},
		pluck="name",
	):
		frappe.db.set_value("Employee", name, EMPLOYEE_FIELD, doc.name)


def follow_the_company(doc, method=None):
	"""Employee validate: a new employee, or one who changes company, is counted as their company counts."""
	if not doc.meta.has_field(EMPLOYEE_FIELD) or not doc.meta.has_field(NOT_COUNTED) or not doc.company:
		return
	held = doc.get(EMPLOYEE_FIELD)
	if held:
		kept = frappe.db.get_value(DOCTYPE, held, ["template", "company"], as_dict=True)
		if not kept or kept.template != KEY or kept.company == doc.company:
			return
		doc.set(EMPLOYEE_FIELD, None)
	elif not doc.is_new():
		return
	if not cint(doc.get(NOT_COUNTED)):
		doc.set(EMPLOYEE_FIELD, agreement_of_company(doc.company))


def _people(company, name) -> dict:
	rows = frappe.get_all(
		"Employee",
		filters={"company": company, "status": "Active"},
		fields=["name", "employee_name", EMPLOYEE_FIELD, NOT_COUNTED],
		order_by="employee_name",
	)
	return {
		"counted": len([row for row in rows if name and row.get(EMPLOYEE_FIELD) == name]),
		"others": [
			{"employee": row.name, "name": row.employee_name, "agreement": row.get(EMPLOYEE_FIELD)}
			for row in rows
			if row.get(EMPLOYEE_FIELD) and row.get(EMPLOYEE_FIELD) != name
		],
		"left_out": [
			{"employee": row.name, "name": row.employee_name} for row in rows if cint(row.get(NOT_COUNTED))
		],
	}


@frappe.whitelist(methods=["POST"])
def count_employee(employee: str, on: int | str) -> dict:
	"""Count the hours of a person, or leave them out: the director who punches no clock, for instance."""
	doc = frappe.get_doc("Employee", employee)
	doc.check_permission("write")
	name = agreement_of_company(doc.company)
	if cint(on):
		held = doc.get(EMPLOYEE_FIELD) or name
		frappe.db.set_value("Employee", employee, {NOT_COUNTED: 0, EMPLOYEE_FIELD: held})
		if held and held == name:
			# at once: the record shows the balance next
			_count(employee, counting_of(name).since or getdate())
	else:
		if doc.get(EMPLOYEE_FIELD) and doc.get(EMPLOYEE_FIELD) != name:
			frappe.throw(_("The hours of this person follow {0}.").format(doc.get(EMPLOYEE_FIELD)))
		frappe.db.set_value("Employee", employee, {NOT_COUNTED: 1, EMPLOYEE_FIELD: None})
	return of_employee(employee)


# ------------------------------------------------------------------------------------------ what waits, and one person's account


def waiting(company: str | None = None, employee: str | None = None) -> list:
	"""The weeks over whose hours over nobody accepted yet, the oldest first."""
	monday = getdate(add_days(getdate(), -getdate().weekday()))
	filters = {
		"needs_approval": 1,
		"approved_by": ["is", "not set"],
		"over": [">", 0],
		"monday": ["<", monday],
	}
	if employee:
		filters["employee"] = employee
	elif company:
		filters["employee"] = [
			"in",
			frappe.get_all("Employee", filters={"company": company}, pluck="name") or [""],
		]
	return frappe.get_all(
		WEEK,
		filters=filters,
		fields=["name", "employee", "employee_name", "monday", "over"],
		order_by="monday asc",
	)


@frappe.whitelist()
def of_employee(employee: str) -> dict:
	"""A person's account as their record shows it, and what may be changed there. Each one reads their own."""
	doc = frappe.get_doc("Employee", employee)
	doc.check_permission("read")
	staff = frappe.has_permission(WEEK, "read")
	if not staff and doc.user_id != frappe.session.user:
		raise frappe.PermissionError
	held = doc.get(EMPLOYEE_FIELD)
	company = agreement_of_company(doc.company)
	days = counting_of(company)
	return {
		"company_counts": bool(company and not days.stopped),
		"stopped": _last_day_counted(days) if held and held == company else None,
		"counted": bool(held),
		"has_weeks": bool(staff and frappe.db.exists(WEEK, {"employee": employee})),
		"left_out": bool(cint(doc.get(NOT_COUNTED))),
		"other_agreement": held if held and held != company else None,
		"may_change": bool(doc.has_permission("write") and staff),
		"account": account_of(employee) if held else None,
	}


def account_of(employee: str) -> dict | None:
	"""The leeway, the hours over kept, those nobody accepted yet, and the last day counted; the caller checked who reads it."""
	from hrms.hr.working_time.agreement import counting
	from hrms.hr.working_time.schedule import counted_days
	from hrms.hr.working_time.store import balance_of

	balance = balance_of(employee)
	if not balance:
		return None
	first, last = counted_days(employee)
	stopped = counting(employee).stopped
	if stopped:
		last = min(last, getdate(add_days(stopped, -1)))
	return {
		"flex": balance.flex,
		"over": balance.over_left,
		"total": balance.total,
		"waiting": flt(sum(flt(row.over) for row in waiting(employee=employee)), 4),
		"until": str(last) if first <= last else None,
	}


def count_again(agreement: str, since: str, employees: list | None = None, replan: int = 0):
	"""Background job: the weeks from a day on, for whoever follows an agreement, or for some of them. `replan`: with their hours of today
	from that day on, not with those the weeks were kept with."""
	for person in frappe.get_all(
		"Employee", filters={EMPLOYEE_FIELD: agreement, "status": "Active"}, pluck="name"
	):
		if employees is None or person in employees:
			_count(person, since, replan)
			frappe.db.commit()  # nosemgrep: a background job, one person at a time


def _count(employee: str, since, replan=0):
	from hrms.hr.working_time.store import record_week

	today = getdate()
	since = max(getdate(since), getdate(add_days(today, -7 * KEPT_BACK)))
	monday = since - datetime.timedelta(days=since.weekday())
	while monday <= today:
		try:
			record_week(employee, monday, replan_from=since if replan else None)
		except Exception:
			frappe.log_error("Working time: a week could not be recorded", frappe.get_traceback())
		monday += datetime.timedelta(days=7)
