# //// Neoffice — added file (no upstream equivalent): what the working-time screens read, in words, with the
# //// rights checked on the server (lot T, neoffice-maintenance#2623).
"""What the screens of the working time show, read on the server with the reader's rights.

`describe` writes a line's value in words, in the reader's language ("43 h", "6 months", "25 %", the rows of a
table); the screens never read the stored JSON. `agreement_view` gives an agreement as its screen shows it: the
lines grouped as the catalogue groups them, each with its value in words, its source and its state, the employees
tied to it and the journal of the confirmations. `attach_employees` ties employees to an agreement, the HR
manager's gesture of the screen and of the template's dialog.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from hrms.hr.working_time import rules as catalogue
from hrms.hr.working_time.agreement import (
	CONFIRMED,
	DEDUCED,
	DOCTYPE,
	EMPLOYEE_FIELD,
	NOT_FOUND,
	TO_CONFIRM,
	counting_of,
)


def hours_minutes(hours, signed=False) -> str:
	"""Hours as « 2 h 33 »; signed, with a plus or a minus sign before them."""
	value = float(hours or 0)
	minutes = round(abs(value) * 60)
	text = f"{minutes // 60} h {minutes % 60:02d}"
	if signed and minutes:
		return ("− " if value < 0 else "+ ") + text
	return text


def _number(value) -> str:
	value = flt(value)
	return str(int(value)) if value.is_integer() else f"{value:g}"


def _amount(kind: str, value) -> str:
	number = _number(value)
	if kind == "hours":
		return _("{0} h").format(number)
	if kind == "percent":
		return _("{0} %").format(number)
	if kind == "months":
		return _("{0} months").format(number) if flt(value) != 1 else _("1 month")
	if kind == "weeks":
		return _("{0} weeks").format(number) if flt(value) != 1 else _("1 week")
	if kind == "days":
		return _("{0} days").format(number) if flt(value) != 1 else _("1 day")
	if kind == "years":
		return _("{0} years").format(number) if flt(value) != 1 else _("1 year")
	return number


def _month_day(value: str) -> str:
	month, day = value.split("-")
	return f"{day}.{month}"


def _vacation_row(row) -> str:
	days = _("{0} days").format(_number(row["days"]))
	parts = []
	if row.get("age_from") is not None:
		parts.append(_("from {0}").format(_number(row["age_from"])))
	if row.get("age_to") is not None:
		parts.append(_("until {0}").format(_number(row["age_to"])))
	if row.get("years_in_company_from"):
		parts.append(_("after {0} years in the company").format(_number(row["years_in_company_from"])))
	return " ".join([days, *parts])


def _time_range_row(row) -> str:
	if row.get("amount_per_hour") is not None:
		rate = _("{0} an hour").format(_number(row["amount_per_hour"]))
	else:
		rate = _("{0} %").format(_number(row.get("percent") or 0))
	return f"{row.get('label') or ''}: {rate}"


def _day(value) -> str:
	return frappe.format(value, {"fieldtype": "Date"}) if value else ""


def _validity(row) -> str:
	return _("{0} to {1}").format(_day(row.get("valid_from")), _day(row.get("valid_to")))


def _years(value, one, many) -> str:
	return one if flt(value) == 1 else many.format(_number(value))


def _minimum_row(row) -> str:
	parts = [row.get("category") or ""]
	if row.get("zone"):
		parts.append(row["zone"])
	if row.get("experience_from"):
		parts.append(
			_years(
				row["experience_from"],
				_("from 1 year of experience"),
				_("from {0} years of experience"),
			)
		)
	if row.get("experience_to") is not None:
		parts.append(
			_years(
				row["experience_to"],
				_("under 1 year of experience"),
				_("under {0} years of experience"),
			)
		)
	amounts = []
	if row.get("monthly") is not None:
		amounts.append(_("{0} a month").format(_number(row["monthly"])))
	if row.get("hourly") is not None:
		amounts.append(_("{0} an hour").format(_number(row["hourly"])))
	return _("{0}: {1} ({2})").format(
		", ".join(part for part in parts if part), " / ".join(amounts), _validity(row)
	)


def _cantonal_row(row) -> str:
	hourly = _("{0} an hour").format(_number(row["hourly"]))
	return _("{0}: {1} ({2})").format(row["canton"], hourly, _validity(row))


def _reduction(value: dict) -> str:
	amounts = [
		_("{0} in year {1} of experience").format(
			_number(item.get("amount") or 0), _number(item.get("experience_year") or 0)
		)
		for item in value.get("amounts") or []
		if isinstance(item, dict)
	]
	head = _("Under {0} of turnover a month").format(_number(value["threshold_monthly"]))
	return " · ".join([head, *amounts])


def _object(key: str, value: dict) -> str:
	if key == "minimum_wage_reduction":
		return _reduction(value)
	if key == "conditional_supplement":
		return _("{0} % when its conditions are met, {1} % otherwise").format(
			_number(value["percent_if_met"]), _number(value["percent_otherwise"])
		)
	if key == "closing_decision":
		choices = [
			option["label"] if isinstance(option, dict) else str(option)
			for option in value.get("options") or []
		]
		shares = _("The employer decides {0} %, the employee {1} %").format(
			_number(flt(value["employer_share"]) * 100), _number(flt(value["employee_share"]) * 100)
		)
		return " · ".join([shares, *choices])
	if key == "payment_above_ceiling":
		parts = [value.get("timing") or ""]
		if value.get("paid_hours_before_supplement") is not None:
			parts.append(
				_("{0} h a year without supplement, then {1} %").format(
					_number(value["paid_hours_before_supplement"]),
					_number(value.get("supplement_percent") or 0),
				)
			)
		return " · ".join(part for part in parts if part)
	if key == "constant_planning":
		parts = [_("{0} h a day").format(_number(value["daily_hours"]))]
		if value.get("workdays_per_week"):
			parts.append(_("{0} days a week").format(_number(value["workdays_per_week"])))
		if value.get("first_date"):
			parts.append(_("from {0}").format(frappe.format(value["first_date"], {"fieldtype": "Date"})))
		return " · ".join(parts)
	if key == "travel_time":
		return value.get("paid") or ""
	texts = [str(item) for item in value.values() if isinstance(item, str)]
	return " · ".join(texts)


def describe(key: str, value) -> str:
	"""A line's value in words, in the reader's language; "" for an empty line."""
	if value in (None, "", []):
		return ""
	spec = catalogue.rule(key)
	if spec.kind in catalogue.NUMBER_KINDS:
		return _amount(spec.kind, value)
	if spec.kind == "choice":
		return _(value)
	if spec.kind == "bool":
		return _("Yes") if value else _("No")
	if spec.kind == "month_day":
		return _month_day(value)
	if spec.kind == "text":
		return value
	if spec.kind == "object":
		return _object(key, value)
	if key == "vacation_entitlement":
		return " · ".join(_vacation_row(row) for row in value)
	if key == "time_range_supplements":
		return " · ".join(_time_range_row(row) for row in value)
	# a table of amounts reads one row a line (the screen keeps the line breaks)
	if key == "minimum_wages":
		return "\n".join(_minimum_row(row) for row in value)
	if key == "cantonal_minimum_wages":
		return "\n".join(_cantonal_row(row) for row in value)
	if key == "company_status_hours":
		return " · ".join(f"{row['status']}: {_amount('hours', row['hours'])}" for row in value)
	if key == "annual_calendar":
		return " · ".join(
			f"{frappe.format(row['from'], {'fieldtype': 'Date'})} – "
			f"{frappe.format(row['to'], {'fieldtype': 'Date'})}: {_amount('hours', row['hours'])}"
			for row in value
		)
	return " · ".join(" ".join(str(item) for item in row.values()) for row in value)


STATE_LABELS = {
	CONFIRMED: "Confirmed",
	TO_CONFIRM: "To confirm",
	DEDUCED: "Deduced, to check",
	NOT_FOUND: "Not found",
}


@frappe.whitelist()
def agreement_view(agreement: str) -> dict:
	"""An agreement as its screen shows it, read with the reader's rights."""
	doc = frappe.get_doc(DOCTYPE, agreement)
	doc.check_permission("read")
	groups, journal = {}, []
	for row in doc.rules:
		spec = catalogue.rule(row.rule)
		try:
			value = catalogue.parse(row.rule, row.value)
		except ValueError:
			value = None
		groups.setdefault(spec.group, []).append(
			{
				"name": row.name,
				"rule": row.rule,
				"label": _(spec.label.msg),
				"value": describe(row.rule, value),
				"source": row.source_title or "",
				"article": row.source_article or "",
				"version": row.source_version or "",
				"url": row.source_url or "",
				"read_on": row.read_on,
				"state": row.state,
				# a line is feminine in French (« confirmée »): the bare word of another app would not agree
				"state_label": _(
					STATE_LABELS.get(row.state, row.state or ""), context="Labour Agreement Rule"
				),
				"confirmed_by": frappe.utils.get_fullname(row.confirmed_by) if row.confirmed_by else "",
				"confirmed_on": row.confirmed_on,
				"note": row.note or "",
				"confirmable": row.state in (TO_CONFIRM, DEDUCED)
				and bool(row.value)
				and bool(row.source_title),
			}
		)
		if row.state == CONFIRMED and row.confirmed_on:
			journal.append(
				{
					"label": _(spec.label.msg),
					"by": frappe.utils.get_fullname(row.confirmed_by),
					"on": row.confirmed_on,
				}
			)
	employees = frappe.get_all(
		"Employee",
		filters={EMPLOYEE_FIELD: agreement},
		fields=["name", "employee_name", "status"],
		order_by="employee_name asc",
	)
	states = [row.state for row in doc.rules]
	expires = getdate(doc.template_expires_on) if doc.template_expires_on else None
	return {
		"name": doc.name,
		"title": doc.agreement_name,
		"kind": _(doc.kind) if doc.kind else "",
		"company": doc.company,
		"template": doc.template,
		"template_version": doc.template_version,
		"template_expires_on": doc.template_expires_on,
		"expired": bool(expires and expires < getdate(nowdate())),
		"read_on": max((row.read_on for row in doc.rules if row.read_on), default=None),
		"total": len(states),
		"confirmed": states.count(CONFIRMED),
		"to_confirm": len([row for group in groups.values() for row in group if row["confirmable"]]),
		"groups": [
			{"key": key, "label": _(catalogue.GROUPS[key].msg), "rows": rows}
			for key in catalogue.GROUPS
			if (rows := groups.get(key))
		],
		"employees": employees,
		"journal": sorted(journal, key=lambda item: item["on"], reverse=True),
		"can_write": doc.has_permission("write"),
	}


@frappe.whitelist()
def attach_employees(agreement: str, employees: str | list | None = None, all_active: int = 0) -> dict:
	"""Tie employees to an agreement: those named, or every active employee of the agreement's company."""
	doc = frappe.get_doc(DOCTYPE, agreement)
	doc.check_permission("read")
	if isinstance(employees, str):
		employees = frappe.parse_json(employees)
	if frappe.utils.cint(all_active):
		filters = {"status": "Active"}
		if doc.company:
			filters["company"] = doc.company
		employees = frappe.get_all("Employee", filters=filters, pluck="name")
	tied = []
	for employee in employees or []:
		person = frappe.get_doc("Employee", employee)
		person.check_permission("write")
		person.db_set(EMPLOYEE_FIELD, agreement)
		tied.append(employee)
	return {"agreement": agreement, "employees": tied}


# ------------------------------------------------------------------------------------------ the weeks and the balance


def _check_reader():
	"""The weeks and the balances are the HR staff's to read (HR manager, HR user)."""
	frappe.has_permission("Working Time Week", "read", throw=True)


def _monday(day):
	import datetime

	day = getdate(day or nowdate())
	return day - datetime.timedelta(days=day.weekday())


def _week_row(row) -> dict | None:
	if not row:
		return None
	return {
		"name": row.name,
		"due": flt(row.due, 4),
		"done": flt(row.done, 4),
		"credited": flt(row.credited, 4),
		"over": flt(row.over, 4),
		"short": flt(row.short, 4),
		"flex": flt(row.get("flex"), 4),
		"legal_excess": flt(row.legal_excess, 4),
		"needs_approval": bool(row.needs_approval),
		"approved_hours": flt(row.approved_hours, 4),
		"approved_by": frappe.utils.get_fullname(row.approved_by) if row.approved_by else "",
		"approved_on": row.approved_on,
	}


@frappe.whitelist()
def team_view(day=None) -> dict:
	"""The week of every active employee tied to an agreement, as the engine kept it."""
	from hrms.hr.working_time.company import waiting

	_check_reader()
	monday = _monday(day)
	employees = frappe.get_all(
		"Employee",
		filters={"status": "Active", EMPLOYEE_FIELD: ["is", "set"]},
		fields=["name", "employee_name", EMPLOYEE_FIELD],
		order_by="employee_name asc",
	)
	fields = [
		"name",
		"employee",
		"due",
		"done",
		"credited",
		"over",
		"short",
		"flex",
		"legal_excess",
		"needs_approval",
		"approved_hours",
		"approved_by",
		"approved_on",
	]
	weeks = {
		row.employee: row
		for row in frappe.get_all(
			"Working Time Week",
			filters={"monday": monday, "employee": ["in", [person.name for person in employees] or [""]]},
			fields=fields,
		)
	}
	return {
		"monday": monday,
		"employees": [
			{
				"employee": person.name,
				"employee_name": person.employee_name,
				"agreement": person.get(EMPLOYEE_FIELD),
				"week": _week_row(weeks.get(person.name)),
			}
			for person in employees
		],
		"can_approve": frappe.has_permission("Working Time Week", "write"),
		# the weeks before this one nobody accepted yet: they are found without turning the pages back
		"waiting": waiting(),
	}


def _correction(found) -> dict | None:
	if not found:
		return None
	return {
		"reason": found["reason"],
		"by": frappe.utils.get_fullname(found["by"]) if found["by"] else "",
		"on": found["on"],
	}


@frappe.whitelist()
def week_view(employee: str, day=None) -> dict:
	"""An employee's week as its screen shows it: the days, the clock, the credits, the figures and the approval.

	A week whose confirmed lines do not settle the hours due is shown indicative (the lines to confirm let in), and
	says so: such a week feeds nothing. Somebody who is not counted any more has the weeks that were kept, as they were."""
	import datetime

	from hrms.hr.working_time.agreement import rules_for
	from hrms.hr.working_time.correction import CORRECTION_DOCTYPE, corrected_days
	from hrms.hr.working_time.week import compute_week, facts_for

	_check_reader()
	person = frappe.get_doc("Employee", employee)
	person.check_permission("read")
	monday = _monday(day)
	sunday = monday + datetime.timedelta(days=6)
	answer = {
		"employee": employee,
		"employee_name": person.employee_name,
		"agreement": person.get(EMPLOYEE_FIELD),
		"monday": monday,
		"sunday": sunday,
	}
	confirmed = rules_for(employee)
	if confirmed is None:
		return {**answer, **_week_kept(employee, monday)}
	facts = facts_for(confirmed, employee, monday)
	week = compute_week(confirmed, facts, monday)
	indicative = week is None
	if indicative:
		every_line = rules_for(employee, confirmed_only=False)
		facts = facts_for(every_line, employee, monday)
		week = compute_week(every_line, facts, monday, indicative=True)
		answer["unconfirmed"] = [_(catalogue.rule(key).label.msg) for key in every_line.unconfirmed]
	corrections = corrected_days(employee, monday, sunday)
	clock = _clock(employee, monday, sunday, corrections)
	leaves = {
		getdate(row.attendance_date): row.leave_type
		for row in frappe.get_all(
			"Attendance",
			filters={
				"employee": employee,
				"docstatus": 1,
				"attendance_date": ["between", [monday, sunday]],
				"leave_type": ["is", "set"],
			},
			fields=["attendance_date", "leave_type"],
		)
	}
	kept = frappe.db.get_value(
		"Working Time Week",
		{"employee": employee, "monday": monday},
		[
			"name",
			"due",
			"done",
			"credited",
			"over",
			"short",
			"legal_excess",
			"needs_approval",
			"approved_hours",
			"approved_by",
			"approved_on",
		],
		as_dict=True,
	)
	order = confirmed.source("employer_order_required")
	answer.update(
		{
			"activity_rate": facts.activity_rate,
			"indicative": indicative,
			"figures": None
			if week is None
			else {
				"weekly_due": week.weekly_due,
				"due": week.due,
				"done": week.done,
				"credited": week.credited,
				"difference": week.difference,
				"tolerance": week.tolerance,
				"over": week.over,
				"short": week.short,
				"legal_excess": week.legal_excess,
				"needs_approval": week.needs_approval,
				"flex": week.flex,
			},
			"days": [
				{
					**entry,
					"clock": clock.get(getdate(entry["date"]), ""),
					"leave_type": leaves.get(getdate(entry["date"])) or "",
					"correction": _correction(corrections.get(getdate(entry["date"]))),
				}
				for entry in (week.days if week else [])
			],
			"kept": _week_row(kept),
			"can_approve": bool(
				kept
				and kept.needs_approval
				and not kept.approved_by
				and frappe.has_permission("Working Time Week", "write")
			),
			"approval_article": order.get("article") or "",
			"can_correct": frappe.has_permission(CORRECTION_DOCTYPE, "create"),
			"legal_weekly_maximum": confirmed.get("legal_weekly_maximum"),
		}
	)
	return answer


def _clock(employee: str, monday, sunday, corrections) -> dict:
	"""{day: what the clock says, in one line}, the arrival nobody clocked the departure of included."""
	from hrms.hr.working_time.supplements import arrivals_left_open, worked_intervals

	found = {}
	for start, end in worked_intervals(employee, monday, sunday):
		found.setdefault(start.date(), []).append(f"{start:%H:%M} – {end:%H:%M}")
	for day, arrival in arrivals_left_open(employee, monday, sunday).items():
		if day not in corrections:
			found.setdefault(day, []).append(f"{arrival:%H:%M} – ?")
	return {day: " · ".join(texts) for day, texts in found.items()}


def _week_kept(employee: str, monday) -> dict:
	"""A week of a person who follows no agreement any more, as it was kept: {} without one."""
	import datetime
	import json

	from hrms.hr.working_time.correction import corrected_days

	name = frappe.db.get_value("Working Time Week", {"employee": employee, "monday": monday})
	if not name:
		return {}
	row = frappe.get_doc("Working Time Week", name)
	days = json.loads(row.days or "[]")
	figures = {
		key: flt(row.get(key), 4)
		for key in ("due", "done", "credited", "difference", "tolerance", "over", "short", "legal_excess")
	}
	rates = [flt(one["plan"]["rate"]) for one in days if one.get("plan")]
	sunday = monday + datetime.timedelta(days=6)
	corrections = corrected_days(employee, monday, sunday)
	clock = _clock(employee, monday, sunday, corrections)
	return {
		"agreement": row.agreement,
		"no_longer_counted": True,
		"activity_rate": rates[-1] if rates else 100,
		"indicative": False,
		"figures": {
			**figures,
			"weekly_due": figures["due"],
			"needs_approval": bool(row.needs_approval),
			"flex": flt(row.flex, 4) if any("flex" in one for one in days) else None,
		},
		"days": [
			{
				**one,
				"clock": clock.get(getdate(one["date"]), ""),
				"leave_type": "",
				"correction": _correction(corrections.get(getdate(one["date"]))),
			}
			for one in days
		],
		"kept": _week_row(row),
		"can_approve": False,
		"can_correct": False,
	}


@frappe.whitelist()
def balance_view(employee: str, day=None) -> dict:
	"""An employee's balance and rest on a day, the agreement's way, read from the weeks kept."""
	import datetime

	from hrms.hr.working_time.agreement import last_agreement_counted, rules_for, rules_of
	from hrms.hr.working_time.store import balance_of, rest_of

	_check_reader()
	person = frappe.get_doc("Employee", employee)
	person.check_permission("read")
	# the balance at the end of the week shown: a week's hours over enter it on its Sunday
	on_date = _monday(day) + datetime.timedelta(days=6) if day else getdate(nowdate())
	answer = {"employee": employee, "employee_name": person.employee_name, "on_date": on_date}
	rules = rules_for(employee)
	if rules is None:
		before = last_agreement_counted(employee)
		if not before:
			return answer
		rules = rules_of(before)
	kind = rules.get("balance_kind")
	if rules.get("target") == catalogue.WORK_SCHEDULE:
		kind = catalogue.WORK_SCHEDULE
		# its accounts go day by day: those of the week that runs are those of yesterday
		today = getdate(nowdate())
		on_date = answer["on_date"] = min(on_date, today)
		answer["until"] = min(on_date, today - datetime.timedelta(days=1))
	balance = balance_of(employee, on_date)
	rest = rest_of(employee, on_date)
	answer.update(
		{
			"kind": kind,
			"kind_label": _(kind) if kind else "",
			"kind_article": rules.source("balance_kind").get("article") or "",
			"fates": {"leeway": rules.get("tolerance_fate"), "overtime": rules.get("overtime_fate")},
			"rule_words": [
				{"label": _(catalogue.rule(key).label.msg), "value": describe(key, rules.get(key))}
				for key in (
					"compensation_months",
					"written_extension_months",
					"payment_threshold_hours",
					"balance_ceiling_hours",
					"balance_floor_hours",
					"overtime_supplement_percent",
					"conditional_supplement",
				)
				if rules.get(key) not in (None, "")
			],
			"balance": None
			if balance is None
			else {
				"total": balance.total,
				"flex": balance.flex,
				"over_left": balance.over_left,
				"lots": balance.lots,
				"payable": balance.payable,
				"lapsed": balance.lapsed,
				"closings": balance.closings,
				"moved": balance.moved,
				"legal": balance.legal,
				"legal_cap": balance.legal_cap,
				"supplement": balance.supplement,
				"warnings": balance.warnings,
			},
			"rest": None
			if rest is None
			else {
				"rest_owed": rest.rest_owed,
				"sundays_owed": rest.sundays_owed,
				"public_holidays": rest.public_holidays,
				"warnings": rest.warnings,
			},
		}
	)
	return answer


# ------------------------------------------------------------------------------------------ the monthly statements

STATEMENT_FIELDS = (
	"name",
	"employee",
	"employee_name",
	"month",
	"status",
	"agreement",
	"period_start",
	"period_end",
	"countersign_expected",
	"due",
	"done",
	"credited",
	"over",
	"short",
	"weeks_count",
	"paid_hours",
	"balance_end",
	"next_expiry",
	"established_by",
	"established_on",
	"copy_given_on",
	"countersigned_by",
	"countersigned_on",
	"retention_until",
	"remark",
	"remark_on",
	"remark_answer",
	"answered_by",
	"answered_on",
	"weeks",
	"payable",
)


def _statement(doc) -> dict:
	import json

	data = {field: doc.get(field) for field in STATEMENT_FIELDS}
	for field in ("weeks", "payable"):
		data[field] = json.loads(doc.get(field) or "[]")
	for field in ("established_by", "countersigned_by", "answered_by"):
		data[f"{field}_name"] = frappe.utils.get_fullname(doc.get(field)) if doc.get(field) else ""
	return data


@frappe.whitelist()
def statement_view(statement: str) -> dict:
	"""A statement as its screens show it: the HR staff read every one, an employee their own only."""
	doc = frappe.get_doc("Working Time Statement", statement)
	doc.check_permission("read")
	return _statement(doc)


def statement_print_data(doc) -> dict:
	"""What the statement's print format shows, in words: the month, the weeks, their sums, the remark and the three
	signatures. Called from the print format (hooks.jinja), after the print view checked the reader's right to print."""
	from frappe.utils import formatdate

	data = _statement(doc)

	def day(value) -> str:
		return formatdate(value) if value else ""

	def signed(who, when) -> str:
		return " · ".join(part for part in (who, day(when)) if part)

	weeks, due, done, net = [], 0.0, 0.0, 0.0
	for week in data["weeks"]:
		week_done = flt(week.get("done")) + flt(week.get("credited"))
		# a statement made before 30.12.2026 holds no `net`
		week_net = flt(week.get("net", flt(week.get("counted_over")) - abs(flt(week.get("short")))))
		due, done, net = due + flt(week.get("due")), done + week_done, net + week_net
		weeks.append(
			{
				"label": _("Week of {0}").format(day(week.get("monday"))),
				"due": hours_minutes(week.get("due")),
				"done": hours_minutes(week_done),
				"over": hours_minutes(week_net, signed=True),
			}
		)
	return {
		"month": formatdate(doc.month, "MMMM yyyy"),
		"employee_name": doc.employee_name,
		"company": frappe.db.get_value("Employee", doc.employee, "company") or "",
		"agreement": doc.agreement or "",
		"period": _("weeks of {0} to {1}").format(day(doc.period_start), day(doc.period_end)),
		"weeks": weeks,
		"total": {
			"due": hours_minutes(due),
			"done": hours_minutes(done),
			"over": hours_minutes(net, signed=True),
		},
		"over": hours_minutes(doc.over),
		"paid": hours_minutes(doc.paid_hours),
		"balance_end": hours_minutes(doc.balance_end),
		"next_expiry": day(doc.next_expiry),
		"remark": doc.remark or "",
		"remark_answer": doc.remark_answer or "",
		"answered_by": data["answered_by_name"],
		"established": signed(data["established_by_name"], doc.established_on),
		"countersigned": signed(data["countersigned_by_name"], doc.countersigned_on)
		if doc.countersigned_by
		else "",
		"countersign_expected": bool(doc.countersign_expected),
		"copy_given_on": day(doc.copy_given_on),
		"retention_until": day(doc.retention_until),
	}


@frappe.whitelist()
def month_view(month=None) -> dict:
	"""The statements of a month for every active employee tied to an agreement: established or not, their state."""
	_check_reader()
	first = getdate(month or nowdate()).replace(day=1)
	employees = frappe.get_all(
		"Employee",
		filters={"status": "Active", EMPLOYEE_FIELD: ["is", "set"]},
		fields=["name", "employee_name", EMPLOYEE_FIELD],
		order_by="employee_name asc",
	)
	statements = {
		row.employee: row
		for row in frappe.get_all(
			"Working Time Statement",
			filters={"month": first, "employee": ["in", [person.name for person in employees] or [""]]},
			fields=["name", "employee", "status", "countersign_expected", "established_on"],
		)
	}
	last = getdate(frappe.utils.get_last_day(first))
	silent = {
		name
		for name in {person.get(EMPLOYEE_FIELD) for person in employees}
		if (days := counting_of(name)).out(first) and days.out(last)
	}
	return {
		"month": first,
		"employees": [
			{
				"employee": person.name,
				"employee_name": person.employee_name,
				"statement": statements.get(person.name),
			}
			for person in employees
			# a month the company counted nothing in has no statement to establish
			if statements.get(person.name) or person.get(EMPLOYEE_FIELD) not in silent
		],
		"can_establish": frappe.has_permission("Working Time Statement", "write"),
	}


@frappe.whitelist()
def establish_month(month) -> dict:
	"""Establish the statements of a month still to establish (never one countersigned), for the HR manager."""
	from hrms.hr.working_time.statement import COUNTERSIGNED, establish_statement

	frappe.has_permission("Working Time Statement", "write", throw=True)
	first = getdate(month).replace(day=1)
	established, kept = [], []
	for row in month_view(first)["employees"]:
		statement = row["statement"]
		if statement and statement.status == COUNTERSIGNED:
			kept.append(row["employee"])
			continue
		if statement:
			continue
		established.append(establish_statement(row["employee"], first))
	return {"established": established, "countersigned": kept}


def has_working_time(employee: str) -> bool:
	"""Whether a person has a working time to read on /my-time: tied to a labour agreement, or a statement already
	established for them. The mobile app shows its « My time » row on it (neoffice_theme's mobile capabilities)."""
	if frappe.get_meta("Employee").has_field(EMPLOYEE_FIELD) and frappe.db.get_value(
		"Employee", employee, EMPLOYEE_FIELD
	):
		return True
	return bool(frappe.db.exists("Working Time Statement", {"employee": employee}))


@frappe.whitelist()
def my_time_summary() -> dict:  # permission-check: ok the signed-in person's own statements only
	"""For the mobile app's « My time » row: whether the signed-in person has a working time to read, and how many of
	their statements wait for their countersignature."""
	from hrms.hr.working_time.statement import ESTABLISHED

	employees = frappe.get_all(
		"Employee", filters={"user_id": frappe.session.user, "status": "Active"}, pluck="name"
	)
	if not employees:
		return {"available": False, "to_countersign": 0}
	return {
		"available": any(has_working_time(employee) for employee in employees),
		"to_countersign": frappe.db.count(
			"Working Time Statement",
			{"employee": ["in", employees], "status": ESTABLISHED, "countersign_expected": 1},
		),
	}


def my_accounts() -> list:  # permission-check: ok the signed-in person's own accounts only
	"""The balances of the person signed in, for /my-time: the leeway, the hours over kept, those that wait, the last day counted."""
	from hrms.hr.working_time.company import account_of

	employees = frappe.get_all(
		"Employee", filters={"user_id": frappe.session.user, "status": "Active"}, pluck="name"
	)
	accounts = [account_of(employee) for employee in employees if has_working_time(employee)]
	return [account for account in accounts if account and account["until"]]


@frappe.whitelist()
def my_statements() -> dict:  # permission-check: ok the signed-in person's own statements only
	"""The statements of the person signed in, newest first: their own, never a colleague's."""
	employees = frappe.get_all("Employee", filters={"user_id": frappe.session.user}, pluck="name")
	if not employees:
		return {"employees": [], "statements": []}
	names = frappe.get_all(
		"Working Time Statement",
		filters={"employee": ["in", employees]},
		pluck="name",
		order_by="month desc",
		limit=24,
	)
	return {
		"employees": employees,
		"statements": [_statement(frappe.get_doc("Working Time Statement", name)) for name in names],
	}
