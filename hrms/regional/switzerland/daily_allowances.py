# //// Neoffice — added file (no upstream equivalent): the allowances a labour agreement pays per day (a lunch away
# //// from home, a day on a site), priced from the days another app counts.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""Allowances per day: what a labour agreement pays for each day a fact of the day gives.

The national construction agreement pays a lunch allowance when no company meal and no return home is possible (at
least 16.-, art. 55 al. 2; the local agreement may pay more) and a site allowance for a day from 5 h 30 of work away from
the place of work of the contract (4.- in 2026, 6.50 in 2027, 9.- from 2028, art. 55 al. 4bis). The days are counted
by whoever knows them (the site reports of the construction app, read by its provider of the payroll); the amount of a
day is the agreement's, kept with its validity and its article in the rule « daily_allowances » of the employee's
labour agreement, confirmed by the client. No number of this code.

The two wage types (6003 lunch, 6004 site) are expenses: no AVS, AC, LAA, IJM or LPP (AVS directives on the
determining salary, Rz 3001-3014), not in the vacation or the 13th's base (agreement, annex 6), box 13.1.1 of the
salary certificate. They are in the source tax's base unless the company's expense regulation is approved by the
canton (circular 45, 3.2.5; Vaud source tax instructions 2026, 4.2.3-4.2.4): the configuration's « Expense Regulation
Approved by Canton » and its date say so (``out_of_source_tax``).
"""

from frappe.utils import flt, getdate

MEAL_CODE, SITE_CODE = "6003", "6004"
FLAT_PER_DAY_CODES = (MEAL_CODE, SITE_CODE)
RULE = "daily_allowances"


def amount_per_day(table, wage_type_code, on_date):
	"""The agreement's amount of a day of this wage type on ``on_date`` (its row valid then), or None."""
	day = getdate(on_date)
	for row in table or []:
		if str(row.get("wage_type") or "") != str(wage_type_code):
			continue
		if row.get("valid_from") and getdate(row["valid_from"]) > day:
			continue
		if row.get("valid_to") and getdate(row["valid_to"]) < day:
			continue
		return flt(row.get("amount"))
	return None


def price(lines, on_date, rules_of_employee):
	"""Price the days of ``lines`` ({key, employee, wage_type_code, days, reason}) at their agreement's amounts.

	``rules_of_employee``: employee -> the confirmed rules of his labour agreement (a dict), or None.

	Returns (priced, unpriced): the priced lines with their ``amount`` and a reason that says « 20 x 17.00 », and the
	lines no confirmed row prices, with why — said, never guessed.
	"""
	priced, unpriced = [], []
	for line in lines:
		rules = rules_of_employee(line["employee"]) or {}
		per_day = amount_per_day(rules.get(RULE), line["wage_type_code"], on_date)
		days = flt(line.get("days"))
		if not per_day:
			unpriced.append({**line, "why": "no_confirmed_amount"})
			continue
		if not days:
			continue
		amount = flt(days * per_day, 2)
		reason = f"{days:g} x {per_day:.2f}"
		if line.get("reason"):
			reason = f"{line['reason']}: {reason}"
		priced.append({**line, "amount": amount, "reason": reason})
	return priced, unpriced


def regulation_approved(config):
	"""True when the company's expense regulation is approved by its canton: the configuration names the canton and
	the date of the approval."""
	return bool(
		config
		and config.get("lohnausweis_expense_regulation_canton")
		and config.get("lohnausweis_expense_regulation_date")
	)


def out_of_source_tax(rows, config):
	"""What the flat allowances per day of a slip take out of its source tax base: all of them when the company's
	expense regulation is approved by its canton, nothing otherwise. ``rows``: (code, amount)."""
	if not regulation_approved(config):
		return 0.0
	return flt(sum(flt(amount) for code, amount in rows if str(code) in FLAT_PER_DAY_CODES), 2)
