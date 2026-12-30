# //// Neoffice — added file (no upstream equivalent): the weeks the engine keeps, the employer's approval of the
# //// hours over, and the balance read from them (lot T, neoffice-maintenance#2623).
"""The weeks kept, and the balance drawn from them.

`record_week` writes an employee's week from the confirmed rules (an indicative week is never written: it feeds
nothing). Its figures follow the clock: when they change after an approval, the approval is withdrawn, since the
employer approved other hours. `approve_week` is the employer's approval, a person and a moment, for all or part
of the hours over; only someone who may write the week approves. `balance_of` gives the balance of an employee on a
day, from the weeks kept: the hours over that wait for an approval are not in it. A week kept also carries its
days of rest (`rest.py`), and `rest_of` gives the rest days owed and the Sundays to compensate on a day.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, flt, get_last_day, getdate, now_datetime, nowdate

from hrms.hr.working_time.agreement import (
	CONFIRMED,
	EMPLOYEE_FIELD,
	EXTENSION_FIELD,
	ROW,
	last_agreement_counted,
	rules_for,
	rules_of,
)
from hrms.hr.working_time.balance import WeekLine, compute_balance, overtime_supplement
from hrms.hr.working_time.rest import rest_account, rest_of_week
from hrms.hr.working_time.week import week_of

WEEK_DOCTYPE = "Working Time Week"
FIGURES = ("due", "done", "credited", "difference", "tolerance", "over", "short", "legal_excess")


def _monday(day):
	day = getdate(day)
	return add_days(day, -day.weekday())


def record_week(employee: str, day, replan_from=None) -> str | None:
	"""Write (or rewrite) the week of `day` for an employee; None when the confirmed rules settle no week.

	The days that are over keep the hours they were planned with, except from `replan_from` on (schedule.fill)."""
	week = week_of(employee, day, replan_from=replan_from)
	monday = _monday(day)
	name = frappe.db.get_value(WEEK_DOCTYPE, {"employee": employee, "monday": monday})
	if week is None:
		return None
	if not name and week.days and all(one.get("out") for one in week.days):
		return None  # the company did not count these days: there is nothing to keep
	if name:
		return _written(frappe.get_doc(WEEK_DOCTYPE, name), week, employee, monday).save().name
	doc = _written(frappe.new_doc(WEEK_DOCTYPE), week, employee, monday)
	try:
		return doc.insert().name
	except frappe.DuplicateEntryError:
		# somebody counted this week at the same moment (the job of the whole company, another page): theirs is there, and
		# the reading above could not see it; it takes these figures
		frappe.clear_last_message()
		held = frappe.get_doc(WEEK_DOCTYPE, doc.name, for_update=True)
		return _written(held, week, employee, monday).save().name


def _written(doc, week, employee: str, monday):
	"""The document of a week with the figures just computed."""
	# with a work schedule the week grows day by day: only other hours over withdraw an approval
	watched = FIGURES if week.flex is None else ("over",)
	changed = any(abs(flt(doc.get(field)) - flt(getattr(week, field))) > 0.004 for field in watched)
	doc.employee = employee
	doc.monday = monday
	doc.agreement = frappe.db.get_value("Employee", employee, EMPLOYEE_FIELD)
	for field in FIGURES:
		doc.set(field, flt(getattr(week, field), 4))
	doc.flex = flt(week.flex, 4)
	doc.needs_approval = 1 if week.needs_approval else 0
	if changed and doc.approved_by:
		doc.approved_by, doc.approved_on, doc.approved_hours = None, None, 0
	doc.days = json.dumps(week.days, default=str)
	rules = rules_for(employee)
	rest = rest_of_week(rules if rules is not None else {}, week.days)
	doc.days_off = rest.days_off
	doc.days_off_missing = rest.missing
	doc.sundays_holidays_worked = flt(sum(day["days"] for day in rest.sundays_holidays), 4)
	doc.compensatory_days = rest.compensatory
	doc.computed_on = now_datetime()
	doc.flags.ignore_permissions = True
	return doc


@frappe.whitelist(methods=["POST"])
def count_anew(employee: str, day: str) -> str | None:
	"""Count a week again with the hours and the activity rate the person has today: they were entered late, or wrong."""
	frappe.has_permission(WEEK_DOCTYPE, "write", throw=True)
	frappe.get_doc("Employee", employee).check_permission("read")
	return record_week(employee, day, replan_from=_monday(day))


@frappe.whitelist()
def approve_week(week: str, hours: float | None = None) -> dict:
	"""The employer approves the hours over of a week (all of them, or `hours`): the person and the moment are kept."""
	doc = frappe.get_doc(WEEK_DOCTYPE, week)
	doc.check_permission("write")
	if not doc.needs_approval:
		frappe.throw(_("This week has no hours over waiting for the employer."))
	wanted = flt(doc.over) if hours in (None, "") else flt(hours)
	if wanted < 0 or wanted > flt(doc.over) + 0.004:
		frappe.throw(_("Between 0 and {0} hours can be approved for this week.").format(flt(doc.over, 2)))
	doc.approved_hours = flt(wanted, 4)
	doc.approved_by = frappe.session.user
	doc.approved_on = now_datetime()
	doc.save()
	return {"week": doc.name, "approved_hours": doc.approved_hours, "by": doc.approved_by}


def counted_over(row) -> float:
	"""The hours over a week brings to the balance: the approved ones when the agreement wants an approval."""
	if row.get("needs_approval"):
		return flt(row.get("approved_hours")) if row.get("approved_by") else 0.0
	return flt(row.get("over"))


def over_lines(row) -> list:
	"""The hours over a week brings, by the supplement left to pay (schedule.py); [] for a week counted another way."""
	from hrms.hr.working_time.schedule import accepted

	by_rate = {}
	for day in json.loads(row.get("days") or "[]"):
		for line in day.get("over_lines") or []:
			by_rate[line["percent"]] = by_rate.get(line["percent"], 0) + flt(line["hours"])
	lines = [{"hours": flt(hours, 4), "percent": percent} for percent, hours in by_rate.items()]
	return accepted(lines, counted_over(row))


def balance_of(employee: str, on_date=None):
	"""The balance of an employee on a day, from the weeks kept; None without an agreement or a way of keeping it. Somebody who is not
	counted any more keeps the one they had."""
	rules = rules_for(employee) or _rules_they_had(employee)
	if rules is None:
		return None
	on_date = getdate(on_date or nowdate())
	rows = frappe.get_all(
		WEEK_DOCTYPE,
		filters={"employee": employee, "monday": ["<=", on_date]},
		fields=[
			"monday",
			"over",
			"short",
			"legal_excess",
			"needs_approval",
			"approved_hours",
			"approved_by",
			"flex",
			"days",
		],
		order_by="monday asc",
	)
	weeks = [
		WeekLine(
			monday=getdate(row.monday),
			over=counted_over(row),
			short=abs(flt(row.short)),
			legal_excess=flt(row.legal_excess),
			flex=flt(row.flex),
			over_lines=over_lines(row),
		)
		for row in rows
	]
	extended = bool(frappe.db.get_value("Employee", employee, EXTENSION_FIELD))
	supplement = overtime_supplement(
		rules,
		recorded=_recorded([week.monday for week in weeks], on_date),
		communicated=_communicated(employee, weeks[0].monday if weeks else None, on_date),
	)
	from hrms.hr.working_time.closing import decisions_of

	return compute_balance(
		rules,
		weeks,
		on_date,
		extended_in_writing=extended,
		supplement=supplement,
		decisions=decisions_of(employee),
		running=on_date == getdate(nowdate()),
	)


def _rules_they_had(employee: str):
	agreement = last_agreement_counted(employee)
	return rules_of(agreement) if agreement else None


def _recorded(mondays, on_date) -> bool:
	"""Whether every week was kept, from the first one to the last week ended by `on_date`."""
	if not mondays:
		return False
	kept = set(mondays)
	last = _monday(add_days(getdate(on_date), -6))
	monday = min(kept)
	while monday <= last:
		if monday not in kept:
			return False
		monday = add_days(monday, 7)
	return True


def _communicated(employee: str, first_monday, on_date) -> bool:
	"""Whether a statement was given for every month ended by `on_date`, from the month of the first week kept."""
	from hrms.hr.working_time.statement import STATEMENT_DOCTYPE

	if not first_monday:
		return False
	given = {
		getdate(month).replace(day=1)
		for month in frappe.get_all(
			STATEMENT_DOCTYPE,
			filters={"employee": employee, "copy_given_on": ["is", "set"]},
			pluck="month",
		)
	}
	month = getdate(first_monday).replace(day=1)
	current = getdate(on_date).replace(day=1)
	while month < current:
		if month not in given:
			return False
		month = getdate(add_days(get_last_day(month), 1))
	return True


def record_recent_weeks():
	"""Scheduler (daily): the last week and this one, and the closings reached, for every active employee tied to
	an agreement. It runs on every site: one query, and a site where no line of an agreement is confirmed leaves at
	once, reading and writing nothing."""
	if not frappe.db.exists(ROW, {"state": CONFIRMED}):
		return
	if not frappe.get_meta("Employee").has_field(EMPLOYEE_FIELD):
		return
	today = getdate(nowdate())
	employees = frappe.get_all(
		"Employee", filters={"status": "Active", EMPLOYEE_FIELD: ["is", "set"]}, pluck="name"
	)
	from hrms.hr.working_time.closing import record_closings

	for employee in employees:
		for day in (add_days(today, -7), today):
			try:
				record_week(employee, day)
			except Exception:
				frappe.log_error("Working time: a week could not be recorded", frappe.get_traceback())
		try:
			record_closings(employee, today)
		except Exception:
			frappe.log_error("Working time: a closing could not be recorded", frappe.get_traceback())


def rest_of(employee: str, on_date=None):
	"""The days of rest of an employee on a day, from the weeks kept; None without an agreement."""
	rules = rules_for(employee)
	if rules is None:
		return None
	on_date = getdate(on_date or nowdate())
	rows = frappe.get_all(
		WEEK_DOCTYPE,
		filters={"employee": employee, "monday": ["<=", on_date]},
		fields=["days"],
		order_by="monday asc",
	)
	weeks = []
	for row in rows:
		days = json.loads(row.days or "[]")
		if days:
			weeks.append((rest_of_week(rules, days), days))
	person = frappe.db.get_value("Employee", employee, ["date_of_joining", "relieving_date"], as_dict=True)
	return rest_account(
		rules, weeks, on_date, employed_from=person.date_of_joining, employed_to=person.relieving_date
	)
