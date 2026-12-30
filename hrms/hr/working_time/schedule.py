# //// Neoffice — added file (no upstream equivalent): the hours of whoever works a schedule, day by day, the leeway around it and the
# //// hours over beyond it (asked on 30.12.2026).
"""The hours of a day set by a work schedule.

A schedule gives the periods of each day (8 to 12 and 13 to 17) and its leeway: how much earlier one may begin and how much later one may
end. Of the time worked in a day:

- up to the hours due, it is the day's work, whenever it was done: 9 to 18 is a full day of eight hours;
- what is more goes to the leeway account, hour for hour, when it was worked within the leeway (until 18:00 here);
- what was worked outside it is an hour over, with the company's supplement, once it reaches the minutes the company sets. Fewer
  minutes stay in the leeway: nobody approves the three minutes of an early arrival.

A lunch nobody clocked is taken out of an interval that covers it whole; an arrival without a departure counts the day as it was planned
and is shown, until HR corrects it. A shortage takes from the leeway. A public holiday, a closing day and a paid leave owe nothing; a compensatory leave is time given back, it
takes from the accounts. All the work of a day nobody plans is over. The supplement of an hour over that falls in a time range (night,
Sunday, public holiday) is what is left above that range's own, which is paid beside it (`supplements.py`): of two supplements the
highest counts, unless the company adds them up.

A day that is over keeps the hours it was planned with: they are written in the week (`Plan.kept`), with the activity rate, and read back
when the week is counted again. Whoever changes a schedule or a rate changes the days to come, not the balance of last month. What a
rotation placed on the planning says is known by its date, and always read again.

`count_day` and `count_week` are pure. What a site knows comes by hooks, so that this app depends on no other: `working_time_plans`,
`f(employees, days) -> {employee: {date: {"periods", "early", "late", "own", "dated"}}}`, the days worked, and those a rotation (`dated`)
leaves free, without periods; `working_time_clocks`,
`f(employee, first, last) -> [(start, end)]`, the time a job's clock recorded (supplements.worked_intervals); `working_time_first_day`,
`f(employee) -> date`, the first of those.
"""

import datetime
import json
import math
from dataclasses import dataclass

import frappe
from frappe.utils import add_days, cint, flt, getdate

from hrms.hr.working_time import rules as catalogue
from hrms.hr.working_time.supplements import highest_percent
from hrms.hr.working_time.week import Week

PLANS, FIRST_DAY = "working_time_plans", "working_time_first_day"
PUBLIC_MARK, CLOSING_MARK = "ch_public_holiday", "ch_company_day"
AT_WORK = ("Present", "Work From Home", "Half Day")


@dataclass(frozen=True)
class Plan:
	periods: tuple  # hours of the day: ((8.0, 12.0), (13.0, 17.0))
	early: int = 0  # minutes one may begin before
	late: int = 0  # minutes one may end after
	own: bool = False  # it names the person: its hours are theirs, whatever their activity rate
	dated: bool = False  # a rotation placed on that very day
	rate: float | None = None  # the activity rate the day was counted with, None for the one of today

	@property
	def minutes(self) -> int:
		return round(sum(end - start for start, end in self.periods) * 60)

	def kept(self, rate) -> dict:
		"""As it is written in the week, with the activity rate of the day."""
		periods = [list(period) for period in self.periods]
		return {
			"periods": periods,
			"early": self.early,
			"late": self.late,
			"own": self.own,
			"rate": flt(rate),
		}

	@property
	def band(self) -> tuple:
		return round(self.periods[0][0] * 60) - self.early, round(self.periods[-1][1] * 60) + self.late

	@property
	def breaks(self) -> list:
		pairs = zip(self.periods, self.periods[1:], strict=False)
		return [
			(round(before[1] * 60), round(after[0] * 60)) for before, after in pairs if after[0] > before[1]
		]


def count_day(rules, facts, day) -> dict:
	"""What a day brings: `due`, `done`, `credited`, `flex` (signed), `over` and its `over_lines`, in hours."""
	plan = facts.plans.get(day)
	seen = facts.attendance.get(day) or {}
	first, last = facts.counted
	out = bool(first and day < first) or any(
		begins <= day and (ends is None or day <= ends) for begins, ends in facts.pauses
	)
	counted = not (out or (last and day > last))
	rate = facts.activity_rate if plan is None or plan.rate is None else plan.rate
	due = float(plan.minutes) if plan else 0.0
	if due and not plan.own and rules.get("pro_rata", True) is not False:
		due = due * flt(rate) / 100
	kind, credited, away = "work" if due else "weekly_off", 0.0, False
	if out:
		due = 0.0
	leave = seen.get("leave")
	absent = {"On Leave": 1.0, "Half Day": 0.5}.get(seen.get("status"), 0.0) if leave else 0.0
	if due and day in facts.closed:
		kind, credited, away = "holiday" if day in facts.public else "closed", due, True
	elif leave == "unpaid":
		due, away = due * (1 - absent), absent == 1
	elif leave == "paid":
		credited, away = due * absent, absent == 1

	planned = plan if plan and due and not away else None
	worked, outside, to_check = 0, [], None
	if day in facts.unfinished and planned and "corrected" not in seen:
		worked, to_check = due - credited, "unfinished"
	else:
		worked, outside = _minutes_worked(facts.intervals.get(day) or [], day, planned, "corrected" in seen)
	if not worked and seen.get("status") in AT_WORK:
		# marked present by a person, without a clock: the hours written, else the day as it was planned
		worked = round(flt(seen.get("working_hours")) * 60) or (0 if "corrected" in seen else due - credited)
	if counted and planned and due > credited and not worked and "corrected" not in seen:
		to_check = "nothing"

	more = worked + credited - due
	over = int(min(len(outside), max(more, 0)))
	if not counted or over < max(cint(rules.get("overtime_from_minutes")), 1):
		over = 0
	flex, lost = (more - over if counted else 0.0), 0.0
	if flex > 0 and rules.get("tolerance_fate") == catalogue.LOST:
		flex, lost = 0.0, flex
	return {
		"date": day,
		"kind": kind,
		"due": flt(due / 60, 4),
		"done": flt(worked / 60, 4),
		"credited": flt(credited / 60, 4),
		"status": seen.get("status"),
		"leave": leave,
		"counted": counted,
		"out": out,
		"plan": plan.kept(rate) if plan else None,
		"dated": day in facts.dated,
		"flex": flt(flex / 60, 4),
		"lost": flt(lost / 60, 4),
		"over": flt(over / 60, 4),
		"over_lines": _by_rate(rules, outside[len(outside) - over :] if over else [], facts.public),
		"to_check": to_check,
	}


def _minutes_worked(intervals, day, plan, as_written) -> tuple:
	"""(the minutes worked, the moments worked outside the leeway). A planned break an interval covers whole was not clocked: it is taken
	out, unless HR wrote these hours."""
	worked, outside = 0, []
	midnight = datetime.datetime.combine(day, datetime.time())
	for start, end in intervals:
		first = int((start - midnight).total_seconds() // 60)
		last = math.ceil((end - midnight).total_seconds() / 60)
		breaks = (
			[] if as_written or not plan else [one for one in plan.breaks if first < one[0] and one[1] < last]
		)
		for minute in range(first, last):
			if any(begins <= minute < ends for begins, ends in breaks):
				continue
			worked += 1
			if plan is None or not plan.band[0] <= minute < plan.band[1]:
				outside.append(midnight + datetime.timedelta(minutes=minute))
	return worked, outside


def accepted(over_lines, hours) -> list:
	"""The hours over the employer accepted, when only a part of the week's: those left with the highest supplement first."""
	kept, left = [], flt(hours)
	for line in sorted(over_lines, key=lambda one: -flt(one["percent"])):
		taken = min(flt(line["hours"]), left)
		if taken > 0:
			kept.append({"hours": flt(taken, 4), "percent": line["percent"]})
			left -= taken
	return kept


def _by_rate(rules, moments, public) -> list:
	"""The hours over by the supplement left to pay, the highest first."""
	rate = flt(rules.get("overtime_supplement_percent"))
	adds_up = rules.get("supplements_cumulate") is True
	minutes = {}
	for moment in moments:
		left = rate if adds_up else max(rate - highest_percent(rules, moment, public), 0.0)
		minutes[left] = minutes.get(left, 0) + 1
	return [
		{"hours": flt(count / 60, 4), "percent": percent}
		for percent, count in sorted(minutes.items(), reverse=True)
	]


def count_week(rules, facts, monday, indicative: bool = False) -> Week:
	days = [count_day(rules, facts, monday + datetime.timedelta(days=offset)) for offset in range(7)]

	def total(key, only_counted=False):
		return flt(sum(day[key] for day in days if day["counted"] or not only_counted), 4)

	over, flex, done = total("over"), total("flex"), total("done")
	legal = rules.get("legal_weekly_maximum")
	excess = max(done - flt(legal), 0.0) if legal else 0.0
	return Week(
		monday=monday,
		days=days,
		weekly_due=total("due"),
		due=total("due"),
		done=done,
		credited=total("credited"),
		difference=flt(flex + over + total("lost"), 4),
		tolerance=total("lost"),
		over=over,
		short=min(flex, 0.0),
		legal_excess=flt(excess, 4),
		needs_approval=bool(over and rules.get("employer_order_required")),
		indicative=indicative,
		warnings=["legal_weekly_maximum"] if excess else [],
		flex=flex,
	)


# ------------------------------------------------------------------------------------------ the database


def fill(facts, employee: str, monday, replan_from=None):
	"""Put into the facts of a week what a schedule is counted from. From `replan_from` on, the hours planned are those of today."""
	from hrms.hr.working_time.agreement import counting
	from hrms.hr.working_time.supplements import unfinished_days, worked_intervals

	days = [getdate(add_days(monday, offset)) for offset in range(7)]
	plans = plans_of(employee, days)
	facts.dated = {day for day, plan in plans.items() if plan.dated}
	for day, plan in plans_kept(employee, monday, replan_from).items():
		if day not in facts.dated:
			plans[day] = plan
	facts.plans = {day: plan for day, plan in plans.items() if plan and plan.periods}
	facts.pauses = counting(employee).pauses
	facts.closed, facts.public = closing_days(employee, days[0], days[-1])
	for start, end in worked_intervals(employee, days[0], days[-1]):
		facts.intervals.setdefault(start.date(), []).append((start, end))
	facts.unfinished = unfinished_days(employee, days[0], days[-1])
	facts.counted = counted_days(employee)


def plans_kept(employee: str, monday, replan_from=None) -> dict:
	"""{date: Plan, None for a day off} of the days of a week that were over when it was last counted: what they were planned with. A day
	a rotation was placed on is not among them, the rotation says it, and taken away it says nothing any more."""
	row = frappe.db.get_value(
		"Working Time Week", {"employee": employee, "monday": monday}, ["days", "computed_on"], as_dict=True
	)
	if not row or not row.computed_on:
		return {}
	until = getdate(row.computed_on)
	if replan_from:
		until = min(until, getdate(replan_from))
	return {
		getdate(day["date"]): _plan(day["plan"]) if day["plan"] else None
		for day in json.loads(row.days or "[]")
		if "plan" in day and not day.get("dated") and getdate(day["date"]) < until
	}


def _plan(one) -> Plan:
	return Plan(
		periods=tuple(tuple(period) for period in one.get("periods") or ()),
		early=cint(one.get("early")),
		late=cint(one.get("late")),
		own=bool(one.get("own")),
		dated=bool(one.get("dated")),
		rate=one.get("rate"),
	)


def hourly_divisor(employee: str, on_date) -> float | None:
	"""The hours a month of a person's salary, for the company that settles no other number: their hours of an average week of the year of
	`on_date`, by 52 weeks and 12 months (40 hours a week give 173.33)."""
	from hrms.hr.working_time.week import activity_rate

	first = getdate(on_date).replace(month=1, day=1)
	days = [getdate(add_days(first, offset)) for offset in range(364)]
	rate = activity_rate(employee) / 100
	minutes = sum(plan.minutes * (1 if plan.own else rate) for plan in plans_of(employee, days).values())
	return flt(minutes / 60 / 12, 2) or None


def plans_of(employee: str, days) -> dict:
	"""{date: Plan} of the days a person works, and of those a rotation leaves free, without periods; {} where nothing on the site keeps
	schedules."""
	for path in frappe.get_hooks(PLANS):
		found = frappe.get_attr(path)([employee], days).get(employee)
		if found:
			return {getdate(day): _plan(one) for day, one in found.items()}
	return {}


def closing_days(employee: str, first, last) -> tuple:
	"""({every day closed}, {public holiday: "holiday"}): the days the company added are closed without being public, and a public holiday
	that falls on a weekly day off is still one."""
	from hrms.utils.holiday_list import get_holiday_list_ranges_for_employee

	meta = frappe.get_meta("Holiday")
	marks = [mark for mark in (PUBLIC_MARK, CLOSING_MARK) if meta.has_field(mark)]
	closed, public = set(), {}
	for one in get_holiday_list_ranges_for_employee(employee, first, last, raise_exception=False) or []:
		for row in frappe.get_all(
			"Holiday",
			filters={
				"parent": one["holiday_list"],
				"holiday_date": ["between", [one["from_date"], one["to_date"]]],
			},
			fields=["holiday_date", "weekly_off", *marks],
		):
			if cint(row.weekly_off) and not cint(row.get(PUBLIC_MARK)):
				continue
			closed.add(getdate(row.holiday_date))
			if not cint(row.get(CLOSING_MARK)):
				public[getdate(row.holiday_date)] = "holiday"
	return closed, public


def counted_days(employee: str) -> tuple:
	"""From the day the company chose, or the day the person first clocked when it is later, to yesterday: whoever never clocks owes
	nothing, and a day is counted once it is over."""
	from hrms.hr.working_time.agreement import counting

	since, clocked = counting(employee).since, first_clocked(employee)
	yesterday = getdate(add_days(getdate(), -1))
	left = frappe.db.get_value("Employee", employee, "relieving_date")
	last = min(yesterday, getdate(left)) if left else yesterday
	if not clocked:
		return getdate(add_days(last, 1)), last
	return max(clocked, since) if since else clocked, last


def first_clocked(employee: str):
	"""The first day the site knows the person worked, from a clock or from a correction."""
	firsts = [
		frappe.db.get_value(doctype, {"employee": employee, **more}, field, order_by=f"{field} asc")
		for doctype, field, more in (
			("Employee Checkin", "time", {}),
			("Attendance", "in_time", {"docstatus": 1, "in_time": ["is", "set"]}),
			("Working Time Correction", "day", {}),
		)
	]
	firsts += [frappe.get_attr(path)(employee) for path in frappe.get_hooks(FIRST_DAY)]
	found = [getdate(one) for one in firsts if one]
	return min(found) if found else None
