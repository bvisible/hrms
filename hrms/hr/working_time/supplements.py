# //// Neoffice — added file (no upstream equivalent): the supplements of the hours worked in the agreement's
# //// time ranges (night, Saturday, Sunday, public holidays), read from the clock (lot T, neoffice-maintenance#2623).
"""The supplements by time range: which hours worked fall in which range of the agreement, at which rate.

The agreement's table (`time_range_supplements`, confirmed by the client) gives each range: its days of the week
(1 = Monday … 7 = Sunday), its hours (`from`, `to`; a range that ends before it starts runs past midnight, into
the next day), its months, whether it is a public holiday's (`day_type`), and a rate in per cent or an amount per
hour. Every minute worked is set against every range:

- without cumulation (`supplements_cumulate` not confirmed true), a minute takes the highest rate that applies; an
  amount per hour applies only where no rate does (a night allowance is never paid on top of a night rate), and
  a rate of 0 % gives nothing;
- with cumulation, every range that applies counts.

A row the company does not use (night work of more than a week, say, where the agreement gives three kinds of
night work) is taken out of the table by the client before confirming it: the engine applies every confirmed row.

`supplement_lines` is pure: the intervals worked and the days that are public holidays come in, one line per day
and range comes out (`date`, `label`, `article`, `hours`, `percent`, `amount_per_hour`). Turning a line into money
is the payroll's: the hourly wage is the monthly one divided by the agreement's `hourly_divisor`.
`worked_intervals` reads the intervals of an employee from their check-ins (an IN, then the next OUT), or from the
attendance's in and out times when there are none; a day the HR manager corrected is read from its correction.
"""

import datetime
from collections import defaultdict

from frappe.utils import flt, get_datetime, getdate

MINUTES_A_DAY = 24 * 60


def _minutes(value) -> int:
	"""'HH:MM' as minutes since midnight; '24:00' is the end of the day."""
	hours, _, minutes = str(value).partition(":")
	return int(hours) * 60 + int(minutes or 0)


def _matches(row, moment: datetime.datetime, holidays) -> bool:
	"""Whether the minute that starts at `moment` falls in the range of `row`."""
	day = moment.date()
	if row.get("months") and moment.month not in row["months"]:
		return False
	start = _minutes(row.get("from") or "00:00")
	end = _minutes(row.get("to") or "24:00")
	now = moment.hour * 60 + moment.minute
	if start == end:
		return _in_a_whole_day(row, day, now, start, holidays)
	if row.get("day_type") == "public_holiday" and holidays.get(day) != "holiday":
		return False
	weekdays = row.get("weekdays") or range(1, 8)
	if start <= end:
		return day.isoweekday() in weekdays and start <= now < end
	yesterday = (day - datetime.timedelta(days=1)).isoweekday()
	return (now >= start and day.isoweekday() in weekdays) or (now < end and yesterday in weekdays)


def _in_a_whole_day(row, day, now, start, holidays) -> bool:
	"""A range that ends at the hour it begins lasts 24 hours: the Sunday of the law runs from Saturday 23:00 to Sunday 23:00 (LTr 18),
	said by the day it begins. A public holiday's begins on its eve, or on the day itself at 00:00."""
	begins = day if now >= start else day - datetime.timedelta(days=1)
	if row.get("day_type") == "public_holiday":
		return holidays.get(begins + datetime.timedelta(days=1) if start else begins) == "holiday"
	return begins.isoweekday() in (row.get("weekdays") or range(1, 8))


def highest_percent(rules, moment: datetime.datetime, holidays) -> float:
	"""The highest rate in per cent of the ranges the minute falls in, 0 for none."""
	return max(
		(
			flt(row.get("percent"))
			for row in rules.get("time_range_supplements") or []
			if _matches(row, moment, holidays)
		),
		default=0.0,
	)


def _applying(table, indexes, cumulate: bool) -> list:
	"""The rows (by index) that count for one minute, among those whose range it falls in."""
	rated = [index for index in indexes if flt(table[index].get("percent")) > 0]
	paid = [index for index in indexes if flt(table[index].get("amount_per_hour")) > 0]
	if cumulate:
		return sorted(set(rated) | set(paid))
	if rated:
		return [max(rated, key=lambda index: flt(table[index].get("percent")))]
	return [max(paid, key=lambda index: flt(table[index].get("amount_per_hour")))] if paid else []


def supplement_lines(rules, intervals, holidays=None) -> list:
	"""One line per day and range for the minutes worked in `intervals` ([(start, end), …]); [] without a table."""
	table = rules.get("time_range_supplements") or []
	if not table:
		return []
	holidays = {getdate(day): kind for day, kind in (holidays or {}).items()}
	cumulate = rules.get("supplements_cumulate") is True
	minutes = defaultdict(int)
	for start, end in intervals:
		moment = get_datetime(start).replace(second=0, microsecond=0)
		end = get_datetime(end)
		while moment < end:
			matching = [index for index, row in enumerate(table) if _matches(row, moment, holidays)]
			for index in _applying(table, matching, cumulate):
				minutes[(moment.date(), index)] += 1
			moment += datetime.timedelta(minutes=1)
	lines = []
	for (day, index), count in sorted(minutes.items()):
		row = table[index]
		lines.append(
			{
				"date": day,
				"label": row.get("label"),
				"article": row.get("article"),
				"hours": flt(count / 60, 4),
				"percent": flt(row.get("percent")) or None,
				"amount_per_hour": flt(row.get("amount_per_hour")) or None,
			}
		)
	return lines


# ------------------------------------------------------------------------------------------ the database


def _punches(employee: str, first, last) -> list:
	import frappe

	return frappe.get_all(
		"Employee Checkin",
		filters={
			"employee": employee,
			"time": ["between", [f"{first} 00:00:00", f"{last + datetime.timedelta(days=1)} 12:00:00"]],
		},
		fields=["time", "log_type"],
		order_by="time asc",
	)


def unfinished_days(employee: str, first, last) -> set:
	"""The days whose last arrival has no departure: somebody forgot to clock out. The day of today is not over."""
	return set(arrivals_left_open(employee, first, last))


def arrivals_left_open(employee: str, first, last) -> dict:
	"""{day: the arrival nobody clocked the departure of}, for the days that are over."""
	first, last = getdate(first), min(getdate(last), getdate() - datetime.timedelta(days=1))
	found, opened = {}, None
	for log in _punches(employee, first, last):
		if log.log_type == "IN":
			if opened:
				found[opened.date()] = opened
			opened = get_datetime(log.time)
		elif log.log_type == "OUT":
			opened = None
	if opened:
		found[opened.date()] = opened
	return {day: arrival for day, arrival in found.items() if first <= day <= last}


def worked_intervals(employee: str, first, last) -> list:
	"""The intervals worked by an employee from `first` to `last` (days): check-ins, else the attendance's times, else what another app's
	clock recorded (hook `working_time_clocks`, a job's clock)."""
	import frappe

	first, last = getdate(first), getdate(last)
	logs = _punches(employee, first, last)
	intervals, opened = [], None
	for log in logs:
		if log.log_type == "IN":
			opened = get_datetime(log.time)
		elif log.log_type == "OUT" and opened:
			if first <= opened.date() <= last:
				intervals.append((opened, get_datetime(log.time)))
			opened = None
	worked_days = {start.date() for start, _ in intervals}
	rows = frappe.get_all(
		"Attendance",
		filters={
			"employee": employee,
			"docstatus": 1,
			"attendance_date": ["between", [first, last]],
			"in_time": ["is", "set"],
			"out_time": ["is", "set"],
		},
		fields=["attendance_date", "in_time", "out_time"],
	)
	for row in rows:
		if getdate(row.attendance_date) not in worked_days:
			intervals.append((get_datetime(row.in_time), get_datetime(row.out_time)))
	known = {start.date() for start, _ in intervals} | {get_datetime(log.time).date() for log in logs}
	for path in frappe.get_hooks("working_time_clocks"):
		for start, end in frappe.get_attr(path)(employee, first, last) or []:
			if start.date() not in known:
				intervals.append((start, end))
	# a day the HR manager corrected is read from the correction, never from the clock (correction.py)
	from hrms.hr.working_time.correction import as_datetimes, corrected_days

	corrected = corrected_days(employee, first, last)
	if corrected:
		intervals = [pair for pair in intervals if pair[0].date() not in corrected]
		for day, correction in corrected.items():
			intervals.extend(as_datetimes(day, correction["intervals"]))
	return sorted(intervals)


def supplements_of(employee: str, first, last) -> list | None:
	"""The supplement lines of an employee from `first` to `last`; None without an agreement."""
	from hrms.hr.working_time.agreement import counting, rules_for
	from hrms.hr.working_time.schedule import closing_days

	rules = rules_for(employee)
	if rules is None:
		return None
	# the day after too: the supplement of a public holiday may begin on its eve; a day the company closes is no public holiday
	_closed, holidays = closing_days(employee, first, getdate(last) + datetime.timedelta(days=1))
	days = counting(employee)
	worked = [
		pair for pair in worked_intervals(employee, first, last) if not days.out(get_datetime(pair[0]).date())
	]
	return supplement_lines(rules, worked, holidays)
