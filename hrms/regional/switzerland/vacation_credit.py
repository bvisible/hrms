# //// Neoffice — added file (no upstream equivalent): the vacation pay of a person paid by the hour, credited with
# //// each salary and paid when the vacation is taken (national construction agreement art. 31 al. 2).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The vacation pay of a person paid by the hour.

Someone paid by the hour earns no salary on the days of his vacation: his vacation pay is a percentage of what he
earns, 8.33 % for four weeks, 10.64 % for five, 13.04 % for six (CO 329d), or the agreement's own (the national
construction agreement: 10.6 % from 20 to 50, 13.0 % before 20 and from 50, art. 31 al. 1). Vacation may not be paid
in money while the contract runs (CO 329d al. 2), so that agreement wants the pay « credited on the payslip with every
pay day and paid when the vacation is taken » (art. 31 al. 2). Two modes, the agreement's or the company's:

- **Credited** (the default): every slip paid by the hour credits the percentage of the vacation base of the month
  (the earnings whose wage type is in the vacation base: hours worked, public holidays, school, the salary kept during
  an absence; never the vacation pay itself) on a line that raises the bases without being paid (wage type 1166):
  AVS, AC, LAA, IJM and LPP are due when the pay is credited (AVS directives on the determining salary, Rz 1010: « a
  remuneration put to an account is acquired when it is booked »), and so is the source tax (ordinance on the source
  tax, OIS art. 2 al. 1: withheld at the payment, the transfer, the credit or the set-off of the benefit; AFC circular
  45, 4.1). When the vacation is taken, its pay is paid from the credit (wage type 1167: in the gross, subject to
  nothing more, in box 1 of the salary certificate). The balance carries over from slip to slip, the first one
  starting from what the previous payroll software left (ch_vacation_credit_opening, for a company that moves its
  payroll here mid-year); what is left at the exit is paid with the last salary. The extra salaries (13th) count the credit in their base, not
  the payment (agreement, annex 6, line 301).
- **With each salary**: the percentage is paid with every salary, on its own line (1160), subject to everything.

The percentage is the employee's own when set (ch_vacation_pay_percent: an apprentice's year, a contract above the
agreement), else the confirmed rule of his labour agreement, by his age (hourly_vacation_pay), else none: a person paid
by the hour without either gets no line, exactly as before.

What the payment of a vacation taken is (its hours times the hourly rate) is said by whoever knows the hours: the
working time of the site, the HR. This module pays only what is left at the exit.
"""

import json

import frappe
from frappe.utils import cint, flt, getdate

from hrms.regional.switzerland.rounding import round_to_5_centimes

CREDIT_CODE = "1166"
PAYMENT_CODE = "1167"
WITH_SALARY_CODE = "1160"
CREDITED, WITH_EACH_SALARY = "Credited, paid when taken", "Paid with each salary"
SLIP_FIELD = "ch_vacation_credit"
EMPLOYEE_PERCENT = "ch_vacation_pay_percent"
# The credit left by the previous payroll software when the company moves its payroll here mid-year.
OPENING_FIELD = "ch_vacation_credit_opening"


def rate_from_table(table, age):
	"""The percentage of the agreement's table that applies at this age (completed years; ``age_to`` excluded), the
	most generous when several do; None when none applies or the age it needs is unknown."""
	rates = []
	for row in table or []:
		if row.get("age_from") is not None and (age is None or age < row["age_from"]):
			continue
		if row.get("age_to") is not None and (age is None or age >= row["age_to"]):
			continue
		rates.append(flt(row.get("percent")))
	return max(rates) if rates else None


def vacation_base(rows):
	"""The vacation base of the earnings ``rows`` (dicts: amount, code, in_vacation_base, bases_only): what the
	month paid of the earnings whose wage type is in the vacation base, never the vacation pay itself."""
	return flt(
		sum(
			flt(row.get("amount"))
			for row in rows
			if cint(row.get("in_vacation_base"))
			and not cint(row.get("bases_only"))
			and str(row.get("code") or "") not in (CREDIT_CODE, PAYMENT_CODE, WITH_SALARY_CODE)
		),
		2,
	)


def compute(percent, mode, base, previous_balance, paid, exiting):
	"""What the slip credits, pays and leaves.

	Args:
		percent: the vacation pay rate of the person (None: no vacation pay line at all).
		mode: CREDITED or WITH_EACH_SALARY.
		base: the vacation base of the month.
		previous_balance: the balance the last slip left.
		paid: what the slip already pays from the credit (wage type 1167 lines entered for the vacation taken).
		exiting: the slip of the exit month.

	Returns:
		None when no rate applies, else {mode, percent, base, credited, with_salary, paid, paid_at_exit, balance}.
	"""
	if not flt(percent):
		return None
	amount = round_to_5_centimes(flt(base) * flt(percent) / 100) if flt(base) else 0.0
	if mode == WITH_EACH_SALARY:
		return {
			"mode": mode,
			"percent": flt(percent),
			"base": flt(base, 2),
			"credited": 0.0,
			"with_salary": amount,
			"paid": flt(paid, 2),
			"paid_at_exit": 0.0,
			"balance": flt(flt(previous_balance) - flt(paid), 2),
		}
	balance = flt(previous_balance) + amount - flt(paid)
	at_exit = flt(balance, 2) if exiting and balance > 0 else 0.0
	return {
		"mode": CREDITED,
		"percent": flt(percent),
		"base": flt(base, 2),
		"credited": amount,
		"with_salary": 0.0,
		"paid": flt(paid, 2),
		"paid_at_exit": at_exit,
		"balance": flt(balance - at_exit, 2),
	}


# --- what the slip and the site say ----------------------------------------------------------------------------


def percent_and_mode(employee, on_date):
	"""(percent or None, mode) of an employee: his own percentage, else his labour agreement's by his age."""
	own = flt(employee.get(EMPLOYEE_PERCENT))  # 0: none of his own (a Percent field is never null)
	rules = None
	try:
		from hrms.hr.working_time.agreement import rules_for

		rules = rules_for(employee.get("name")) if employee.get("name") else None
	except ImportError:
		rules = None
	mode = (rules.get("hourly_vacation_pay_mode") if rules else None) or CREDITED
	if own:
		return own, mode
	if not rules or not rules.get("hourly_vacation_pay"):
		return None, mode
	age = _completed_years(employee.get("date_of_birth"), on_date)
	return rate_from_table(rules.get("hourly_vacation_pay"), age), mode


def _completed_years(since, on_date):
	if not since:
		return None
	since, on_date = getdate(since), getdate(on_date)
	return on_date.year - since.year - ((on_date.month, on_date.day) < (since.month, since.day))


def previous_balance(doc):
	"""The balance the employee's last submitted slip before this one left; before his first slip with a credit, the
	balance the previous payroll software left (ch_vacation_credit_opening)."""
	if not frappe.db.has_column("Salary Slip", SLIP_FIELD):
		return 0.0
	value = frappe.db.get_value(
		"Salary Slip",
		{
			"employee": doc.employee,
			"company": doc.company,
			"docstatus": 1,
			"start_date": ("<", getdate(doc.start_date)),
			SLIP_FIELD: ("is", "set"),
		},
		SLIP_FIELD,
		order_by="start_date desc",
	)
	if not value:
		return _opening(doc.employee)
	try:
		return flt(json.loads(value).get("balance"))
	except (TypeError, ValueError):
		return 0.0


def _opening(employee):
	if not employee or not frappe.db.has_column("Employee", OPENING_FIELD):
		return 0.0
	return flt(frappe.db.get_value("Employee", employee, OPENING_FIELD))


def stored(doc):
	"""The vacation credit recorded on a slip (dict), empty when none."""
	value = doc.get(SLIP_FIELD) if hasattr(doc, "get") else None
	if not value:
		return {}
	return json.loads(value) if isinstance(value, str) else value
