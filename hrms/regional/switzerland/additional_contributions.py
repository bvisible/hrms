# //// Neoffice — added file (no upstream equivalent): the contributions a branch, a canton or a pension fund adds
# //// to the federal ones, each with its own rates, period of validity, base, ceiling and people.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""Other contributions: what a branch, a canton or a pension fund adds to AVS, AC, LAA, IJM and LPP.

A construction company of the canton of Vaud deducts, besides the federal contributions, a transition pension
of its branch's retirement fund (employee and employer, rates rising in 2027 and 2028), a professional solidarity
contribution (employee) with the employer's contribution for the next generation, and the canton's contribution
to the supplementary benefits for families (employee and employer). Another canton, another branch, another
fund: other lines, other rates. None of them is a number of this code.

Each one is a row of the company's default Social Insurance Configuration (``additional_contributions``):
- the salary components of the employee's share and of the employer's (their wage type says where they go on
  the salary certificate and in the ledger);
- the rates of each share, and the period they are valid in (a rate that changes is a second row);
- the base it is computed on: the AVS base by default (so a pensioner's monthly exemption of the AVS applies),
  or the AC, LAA, IJM, LPP base, or the gross;
- a yearly ceiling, cumulated over the year and prorated to the contribution days like every Swiss ceiling
  (Swissdec guidelines 7.12, ceilings.py): none, the LAA's, or an amount;
- who pays it: from the year the employee reaches an age (counted by calendar year, as AVS counts it), until the
  reference age or not, and only the employees of one labour agreement or everyone.

A configuration without rows changes nothing: the hook reads no row and touches no slip line.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from hrms.regional.switzerland.ceilings import month_insured
from hrms.regional.switzerland.rounding import round_to_5_centimes

TABLE = "Swiss Additional Contribution"
FIELD = "additional_contributions"

BASE_AVS, BASE_AC, BASE_LAA, BASE_IJM, BASE_LPP, BASE_GROSS = "AVS", "AC", "LAA", "IJM", "LPP", "Gross"
# The base a row names -> (the key of the slip's bases, the key of the year-to-date bases).
BASE_KEYS = {
	BASE_AVS: ("avs_base", "avs"),
	BASE_AC: ("ac_base", "ac"),
	BASE_LAA: ("laa_base", "laa"),
	BASE_IJM: ("ijm_base", "ijm"),
	BASE_LPP: ("lpp_base", "lpp"),
	BASE_GROSS: ("gross_total", "gross"),
}
CEILING_NONE, CEILING_LAA, CEILING_AMOUNT = "None", "LAA Ceiling", "Amount"

ROW_FIELDS = (
	"name",
	"idx",
	"employee_component",
	"employer_component",
	"rate_employee",
	"rate_employer",
	"base",
	"valid_from",
	"valid_to",
	"ceiling",
	"ceiling_amount",
	"from_age",
	"until_reference_age",
	"labour_agreement",
)


def rows_of(config):
	"""The configuration's rows, in their order. The configuration is read with frappe.db.get_value, which
	never carries child tables, so they are read here."""
	if not config or not config.get("name") or not frappe.db.table_exists(TABLE):
		return []
	return frappe.get_all(
		TABLE,
		filters={
			"parent": config.get("name"),
			"parenttype": "Swiss Social Insurance Config",
			"parentfield": FIELD,
		},
		fields=list(ROW_FIELDS),
		order_by="idx asc",
	)


def components_of(rows):
	"""Every component a row names: the hook keeps each of them in step, zero when no row applies."""
	return {c for row in rows for c in (row.get("employee_component"), row.get("employer_component")) if c}


def valid_in(row, start, end):
	"""Whether the row's period of validity meets the pay period [start, end]."""
	start, end = getdate(start), getdate(end)
	if row.get("valid_from") and getdate(row.get("valid_from")) > end:
		return False
	if row.get("valid_to") and getdate(row.get("valid_to")) < start:
		return False
	return True


def applies_to(row, person):
	"""Whether the row charges this person.

	``person``: calendar_age (the year of the period minus the year of birth, None when unknown),
	past_reference_age (bool), labour_agreement (the employee's, or None).
	"""
	from_age = cint(row.get("from_age"))
	if from_age:
		age = person.get("calendar_age")
		if age is None or age < from_age:
			return False
	if cint(row.get("until_reference_age")) and person.get("past_reference_age"):
		return False
	agreement = row.get("labour_agreement")
	if agreement and person.get("labour_agreement") != agreement:
		return False
	return True


def ceiling_of(row, laa_ceiling):
	"""The yearly ceiling of a row, or None."""
	kind = row.get("ceiling") or CEILING_NONE
	if kind == CEILING_LAA:
		return flt(laa_ceiling) or None
	if kind == CEILING_AMOUNT:
		return flt(row.get("ceiling_amount")) or None
	return None


def compute(rows, bases, start, end, person, ytd=None, period=None, laa_ceiling=None):
	"""What each component of the rows deducts on this slip.

	Args:
		rows: the configuration's rows.
		bases: the slip's bases, as payroll_hooks computes them (avs_base, ac_base, …, gross_total), after the
			AVS status of the employee (a pensioner's exemption) has been applied.
		start, end: the pay period.
		person: see ``applies_to``.
		ytd, period: the year-to-date bases and (days before, days of the period), for the ceilings.
		laa_ceiling: the LAA's yearly ceiling (the configuration's, or the legal one).

	Returns:
		{component: {"amount": float, "base": float, "rate": float}} for every component a row names; a
		component no valid row charges this person comes back at zero. Two rows valid in the same period
		for the same component add up (the configuration refuses them, see check_overlaps).
	"""
	result = {c: {"amount": 0.0, "base": 0.0, "rate": 0.0} for c in components_of(rows)}
	for row in rows:
		if not valid_in(row, start, end) or not applies_to(row, person):
			continue
		slip_key, ytd_key = BASE_KEYS.get(row.get("base") or BASE_AVS, BASE_KEYS[BASE_AVS])
		base = flt(bases.get(slip_key))
		ceiling = ceiling_of(row, laa_ceiling)
		if ceiling and period:
			base = month_insured((ytd or {}).get(ytd_key), period[0], base, period[1], 0, ceiling)
		elif ceiling:
			base = min(base, ceiling / 12)
		for component, rate in (
			(row.get("employee_component"), flt(row.get("rate_employee"))),
			(row.get("employer_component"), flt(row.get("rate_employer"))),
		):
			if not component or not rate:
				continue
			entry = result[component]
			entry["amount"] = flt(entry["amount"] + round_to_5_centimes(base * rate / 100), 2)
			entry["base"] = flt(base, 2)
			entry["rate"] = rate
	return result


def check_overlaps(rows):
	"""Refuse two rows that charge the same component over the same days: the slip would add them up.

	Returns the error message, or None."""
	by_component = {}
	for row in rows:
		for component in (row.get("employee_component"), row.get("employer_component")):
			if component:
				by_component.setdefault(component, []).append(row)
	for component, charged in by_component.items():
		for i, first in enumerate(charged):
			for second in charged[i + 1 :]:
				if first.get("labour_agreement") != second.get("labour_agreement"):
					continue  # two agreements: two groups of people
				if _periods_meet(first, second):
					return _(
						"Other contributions, rows {0} and {1}: {2} is charged twice over the same days."
					).format(first.get("idx"), second.get("idx"), _(component))
	return None


def _periods_meet(a, b):
	far_past, far_future = getdate("1900-01-01"), getdate("2999-12-31")
	a_from = getdate(a.get("valid_from")) if a.get("valid_from") else far_past
	a_to = getdate(a.get("valid_to")) if a.get("valid_to") else far_future
	b_from = getdate(b.get("valid_from")) if b.get("valid_from") else far_past
	b_to = getdate(b.get("valid_to")) if b.get("valid_to") else far_future
	return a_from <= b_to and b_from <= a_to
