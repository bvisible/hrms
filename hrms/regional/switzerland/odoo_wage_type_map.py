# //// Neoffice — added file (no upstream equivalent): translation of our Swiss wage types
# //// into the payslip input codes of a Swissdec-certified Odoo instance.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""Translate our wage type codes into a certified Odoo's payslip input codes.

When a certified third party transmits the ELM declaration for us, the gross
amounts are injected into it as ``hr.payslip.input`` records, each pointing at an
``hr.payslip.input.type`` whose code is ``WT_<swissdec code>``. Most of our codes
map straight through, because both catalogues follow the Swissdec numbering.

Some do not, and those are the dangerous ones: injecting an amount under a code
the recipient does not know produces a declaration that is *accepted* and
*wrong*. So every divergence is listed here explicitly, with its reason, and
anything unmapped raises instead of guessing.

Verified 2026-09-22 against the Swissdec ELM guidelines (whose test-example
Lohnartenstamm is authoritative for certification) and against the catalogue of
an Odoo instance certified ELM 5.3 (Zert-Nr. 1203.25).
"""

# Our code -> the Swissdec code to declare it under. Only divergences appear here;
# everything else maps to itself.
WAGE_TYPE_TRANSLATION = {
	# The 13th month. 1180/1181/1182 describe HOW it is paid (as a percentage,
	# paid out, computed); the Swissdec guidelines declare it under 1200
	# ("1200 / 13. Monatslohn" in the ELM test examples).
	"1180": "1200",
	"1181": "1200",
	"1182": "1200",
	# Gratification: the certified catalogue numbers it 1204. Our 1201 is a
	# variant of the same thing.
	"1201": "1204",
	# Holiday pay: we split "computed" and "paid out"; the standard declares both
	# as holiday compensation.
	"1164": "1162",
	"1165": "1162",
}

# Codes we hold that have NO counterpart to inject, with the reason. Injecting
# them is a bug, not a gap — hence a dedicated list rather than a silent skip.
NOT_INJECTABLE = {
	"1007": "weekly salary — no standard counterpart; declare the hours under 1005 instead",
	"1951": "home-to-work travel allowance — no standard counterpart; use 1055 or an expense",
	"6000": "expenses are not wage types: they go through the expense channel, not a payslip input",
	"6001": "expenses — see 6000",
	"6002": "expenses — see 6000",
	"6010": "expenses — see 6000",
	"6020": "expenses — see 6000",
	"6030": "expenses — see 6000",
	"6040": "expenses — see 6000",
	"6050": "expenses — see 6000",
	"6060": "expenses — see 6000",
	"6070": "expenses — see 6000",
	# The allowances a labour agreement pays per day (6003 lunch, 6004 site) are expenses too: no AVS, AC, LAA, IJM or
	# LPP, and the certified catalogue has no input for them (daily_allowances.py). Where they are in our source tax
	# base, the relay stops the person instead (odoo_relay._allowances_blocker).
	"6003": "allowance per day of a labour agreement (lunch) — an expense, see 6000",
	"6004": "allowance per day of a labour agreement (site) — an expense, see 6000",
}

# Codes the certified payroll does not declare, though they are wages: skipping them would leave a salary out of the
# declaration, so they are never skipped. The relay stops the person before the push (odoo_relay._blocker). Measured on
# 2026-12-07: an input of 1160 or 1161 is taken, then no rule of that payroll reads it (its AVS base left out 383.20 of
# 4 460.90); 1166 and 1167 are not input types there at all, the hub refuses them.
NOT_DECLARED = {
	"1160": "vacation pay with each salary — the certified payroll computes its own from the contract, reads no input",
	"1161": "public holiday pay — the certified payroll reads no input of it",
	"1166": "vacation credit of an hourly worker, subject when credited — the certified payroll makes a provision "
	"subject to nothing and taxes the payment instead",
	"1167": "payment from the vacation credit, subject to nothing more — no counterpart in the certified payroll",
}


class UnmappedWageType(ValueError):
	"""Raised rather than guessing a code: a wrong code declares a wrong salary."""


class NotDeclaredWageType(UnmappedWageType):
	"""A wage the certified payroll would leave out: raised even when other codes are skipped."""


def not_declared(rows):
	"""The codes of ``[{"code", "amount"}]`` with an amount that the certified payroll would leave out, sorted."""
	return sorted(
		{
			str(row.get("code") or "").strip()
			for row in rows
			if str(row.get("code") or "").strip() in NOT_DECLARED and round(float(row.get("amount") or 0), 2)
		}
	)


def to_odoo_input_code(wage_type_code, strict=True):
	"""The ``hr.payslip.input.type`` code to inject this wage type under.

	Args:
		wage_type_code: our Swiss wage type code, e.g. "1000" or 1000.
		strict: raise on a code that must not be injected; return None if False.

	Returns:
		"WT_<code>", or None when the code is not injectable and strict is False.

	Raises:
		UnmappedWageType: the code is expenses, a deduction, or has no counterpart.
		NotDeclaredWageType: the code is a wage the certified payroll would leave out, whatever ``strict`` says.
	"""
	code = str(wage_type_code or "").strip()
	if not code:
		raise UnmappedWageType("empty wage type code")

	if code in NOT_DECLARED:
		raise NotDeclaredWageType(
			f"wage type {code} is not declared by the certified payroll: {NOT_DECLARED[code]}"
		)

	if code in NOT_INJECTABLE:
		if strict:
			raise UnmappedWageType(f"wage type {code} must not be injected: {NOT_INJECTABLE[code]}")
		return None

	return "WT_" + WAGE_TYPE_TRANSLATION.get(code, code)


def translate_earnings(rows, strict=True):
	"""Translate ``[{"code": ..., "amount": ...}, ...]`` into injectable inputs.

	Amounts landing on the same target code are summed: 1180 and 1181 both
	declare under 1200, and two inputs of the same type on one payslip would
	either be rejected or double-counted. A wage the certified payroll would
	leave out raises even when ``strict`` is False, unless its amount is nil.
	"""
	totals = {}
	skipped = []
	for row in rows:
		try:
			target = to_odoo_input_code(row.get("code"), strict=strict)
		except NotDeclaredWageType:
			if round(float(row.get("amount") or 0), 2):
				raise
			target = None
		except UnmappedWageType:
			if strict:
				raise
			target = None
		if target is None:
			skipped.append(row.get("code"))
			continue
		totals[target] = round(totals.get(target, 0.0) + float(row.get("amount") or 0), 2)

	return {
		"inputs": [{"code": code, "amount": amount} for code, amount in sorted(totals.items())],
		"skipped": skipped,
	}
