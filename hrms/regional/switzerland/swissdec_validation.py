# //// Neoffice — added file (no upstream equivalent): pre-export validation of the ELM declaration
# //// (employee, company and salary completeness) — the transmitter rejects late.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""Swissdec ELM pre-export validation engine.

Validates employee data, company data, and salary data completeness
before generating the ELM XML export.
"""

import re
from dataclasses import dataclass, field
from typing import Optional

import frappe
from frappe import _
from frappe.utils import flt

from hrms.regional.switzerland.constants import SWISS_CANTONS
from hrms.regional.switzerland.tax_at_source_category import (
	detect_split_required,
	resolve_tax_at_source_category,
)


@dataclass
class ValidationResult:
	"""Single validation finding."""

	level: str  # "error", "warning", "info"
	employee: Optional[str] = None
	field_name: Optional[str] = None
	message: str = ""


def validate_declaration(employees_data, company_data, config=None, declaration_type=None,
	original_declaration=None):
	"""Run all validation checks on a declaration.

	Args:
		employees_data: list of dicts, each with employee_doc and salary_data.
		company_data: dict with company document fields.
		config: Optional Swiss Social Insurance Config dict.
		declaration_type: "Year-End", "Monthly", or "Correction".
		original_declaration: Name of original declaration (for Correction type).

	Returns:
		list of ValidationResult.
	"""
	results = []

	# Validate company
	results.extend(_validate_company(company_data))

	# Validate correction reference
	if declaration_type == "Correction":
		results.extend(_validate_correction(original_declaration))

	# Validate each employee
	for emp_data in employees_data:
		emp_doc = emp_data.get("employee_doc", {})
		salary_data = emp_data.get("salary_data", {})
		results.extend(_validate_employee(emp_doc))
		results.extend(_validate_salary_data(salary_data, emp_doc, config))

	return results


def _validate_correction(original_declaration):
	"""Check that a correction declaration references a valid original.

	Args:
		original_declaration: Name of the original declaration (or empty).

	Returns:
		list of ValidationResult.
	"""
	results = []

	if not original_declaration:
		results.append(
			ValidationResult(
				level="warning",
				message=_("No original declaration referenced. Recommended for corrective declarations."),
			)
		)
	else:
		import frappe

		if not frappe.db.exists("Swissdec Declaration", original_declaration):
			results.append(
				ValidationResult(
					level="error",
					field_name="original_declaration",
					message=_("Original declaration '{0}' does not exist.").format(original_declaration),
				)
			)
		else:
			status = frappe.db.get_value("Swissdec Declaration", original_declaration, "status")
			if status != "Accepted":
				results.append(
					ValidationResult(
						level="warning",
						field_name="original_declaration",
						message=_("Original declaration status is '{0}', expected 'Accepted'.").format(
							_(status)
						),
					)
				)

	return results


def _validate_company(company_data):
	"""Check company has required Swissdec fields.

	Args:
		company_data: dict with company fields.

	Returns:
		list of ValidationResult.
	"""
	results = []

	uid_bfs = company_data.get("ch_uid_bfs") or ""
	if not uid_bfs:
		results.append(
			ValidationResult(
				level="warning",
				field_name="ch_uid_bfs",
				message=_("Company UID-BFS number is missing. Required for salary declarations (ELM)."),
			)
		)
	elif not validate_uid_bfs(uid_bfs):
		results.append(
			ValidationResult(
				level="error",
				field_name="ch_uid_bfs",
				message=_("Invalid UID-BFS format: {0}. Expected: CHE-XXX.XXX.XXX").format(uid_bfs),
			)
		)

	if not company_data.get("company_name"):
		results.append(
			ValidationResult(
				level="error",
				field_name="company_name",
				message=_("Company name is required."),
			)
		)

	return results


def _validate_employee(employee_doc):
	"""Check employee has required ELM fields.

	Args:
		employee_doc: dict-like with employee fields.

	Returns:
		list of ValidationResult.
	"""
	results = []
	emp_name = employee_doc.get("name") or employee_doc.get("employee") or "Unknown"

	# AVS number
	avs = employee_doc.get("ch_avs_number") or ""
	if not avs:
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				field_name="ch_avs_number",
				message=_("AVS number is missing."),
			)
		)
	elif not validate_avs_number(avs):
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				field_name="ch_avs_number",
				message=_("Invalid AVS number format: {0}").format(avs),
			)
		)

	# Date of birth
	if not employee_doc.get("date_of_birth"):
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				field_name="date_of_birth",
				message=_("Date of birth is missing."),
			)
		)

	# Fiscal canton
	canton = employee_doc.get("ch_fiscal_canton") or ""
	if not canton:
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				field_name="ch_fiscal_canton",
				message=_("Fiscal canton is missing."),
			)
		)
	elif canton not in SWISS_CANTONS:
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				field_name="ch_fiscal_canton",
				message=_("Invalid canton: {0}").format(canton),
			)
		)

	# Nationality
	if not employee_doc.get("ch_nationality"):
		results.append(
			ValidationResult(
				level="warning",
				employee=emp_name,
				field_name="ch_nationality",
				message=_("Nationality is not set. Recommended for ELM."),
			)
		)

	# Permit type for non-Swiss
	nationality = employee_doc.get("ch_nationality") or ""
	if nationality and nationality != "Switzerland":
		if not employee_doc.get("ch_permit_type"):
			results.append(
				ValidationResult(
					level="warning",
					employee=emp_name,
					field_name="ch_permit_type",
					message=_("Permit type not set for non-Swiss employee."),
				)
			)

	# QST fields if subject to source tax
	if employee_doc.get("ch_qst_subject"):
		if not employee_doc.get("ch_qst_tariff_letter") and not employee_doc.get("ch_qst_tariff_code"):
			results.append(
				ValidationResult(
					level="error",
					employee=emp_name,
					field_name="ch_qst_tariff_code",
					message=_("Source tax tariff code is missing for QST-subject employee."),
				)
			)

	# Cross-border fields
	if employee_doc.get("ch_is_cross_border"):
		if not employee_doc.get("ch_residence_country"):
			results.append(
				ValidationResult(
					level="error",
					employee=emp_name,
					field_name="ch_residence_country",
					message=_("Residence country is missing for cross-border worker."),
				)
			)

	results.extend(_validate_sex(employee_doc))

	return results


def _validate_sex(employee_doc):
	"""The ELM SexType admits only M and F, and so does the AVS register.

	A Gender record that is neither — "Autre", "Other" — cannot be declared; the
	employee's sex as held by the compensation office has to be set.
	"""
	from hrms.regional.switzerland.insurance_solutions import normalize_sex

	value = employee_doc.get("gender")
	if normalize_sex(value):
		return []
	emp_name = employee_doc.get("name") or employee_doc.get("employee") or "Unknown"
	return [
		ValidationResult(
			level="error",
			employee=emp_name,
			field_name="gender",
			message=(
				_(
					"Sex '{0}' cannot be declared: the ELM only admits M or F. Record the employee's sex as held by the AVS compensation office."
				).format(value)
				if value
				else _("Sex is missing: the ELM declaration requires M or F.")
			),
		)
	]


def _validate_salary_data(salary_data, employee_doc, config=None):
	"""Check salary data consistency.

	Args:
		salary_data: dict from get_annual_salary_summary().
		employee_doc: dict-like with employee fields.
		config: Optional Swiss Social Insurance Config dict.

	Returns:
		list of ValidationResult.
	"""
	results = []
	emp_name = employee_doc.get("name") or employee_doc.get("employee") or "Unknown"

	if not salary_data or not salary_data.get("months_worked"):
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				message=_("No salary slips found for the declaration period."),
			)
		)
		return results

	gross = flt(salary_data.get("total_gross"))
	if gross <= 0:
		results.append(
			ValidationResult(
				level="warning",
				employee=emp_name,
				message=_("Total gross salary is zero or negative."),
			)
		)

	# Check AVS contributions are present
	avs_ee = flt(salary_data.get("avs_employee"))
	if gross > 0 and avs_ee == 0:
		results.append(
			ValidationResult(
				level="warning",
				employee=emp_name,
				field_name="avs_employee",
				message=_("No AVS employee contributions found despite positive gross salary."),
			)
		)

	# Check source tax if employee is QST-subject
	if employee_doc.get("ch_qst_subject"):
		qst = flt(salary_data.get("source_tax_total"))
		category = resolve_tax_at_source_category(employee_doc)
		if qst == 0 and gross > 0 and (not category or category["withhold"]):
			# A category that withholds nothing (SFN under the French agreement,
			# NON/NOY on a correction) is SUPPOSED to show zero tax, so warning
			# about it would train people to ignore this check.
			results.append(
				ValidationResult(
					level="warning",
					employee=emp_name,
					field_name="source_tax_total",
					message=_("No source tax withheld for QST-subject employee."),
				)
			)

		conflict = detect_split_required(_paid_wage_type_codes(salary_data), category)
		if conflict:
			results.append(
				ValidationResult(
					level="error",
					employee=emp_name,
					field_name="ch_qst_predefined_category",
					message=_split_conflict_message(conflict),
				)
			)

	return results


def _split_conflict_message(conflict):
	"""The conflict found by detect_split_required, in the user's language.

	tax_at_source_category stays free of Frappe, so its English message is written again here, by
	reason, where it can be translated. The two texts say the same thing.
	"""
	if conflict.get("reason") == "board_fee_under_tariff_code":
		return _(
			"Board fees ({0}) are declared under tariff code {1}, but a non-resident board member is taxed on them at a linear rate under HEN/HEY. Enter the person twice — one personnel number for the salary, one for the fee — as the ELM guidelines require."
		).format(", ".join(conflict["board_wage_types"]), conflict["category"])
	if conflict.get("reason") == "salary_under_board_fee_category":
		return _(
			"Ordinary salary ({0}) is declared under the board-fee category {1}, which taxes it at a linear rate. Enter the person twice — one personnel number for the salary, one for the fee."
		).format(", ".join(conflict["other_wage_types"]), conflict["category"])
	return conflict["message"]


def _paid_wage_type_codes(salary_data):
	"""Wage type codes actually paid in the period, from the component totals.

	``component_totals`` is keyed by Salary Component name, so the codes have to
	be looked up. Only components with a non-zero amount count: a component that
	exists but paid nothing says nothing about how the person must be declared.
	"""
	totals = (salary_data or {}).get("component_totals") or {}
	names = [name for name, amount in totals.items() if flt(amount)]
	if not names:
		return []
	rows = frappe.get_all(
		"Salary Component",
		filters={"name": ["in", names]},
		fields=["ch_wage_type_code"],
	)
	return [r.ch_wage_type_code for r in rows if r.ch_wage_type_code]


def validate_avs_number(avs_number):
	"""Validate AVS number format and check digit.

	Swiss AVS/AHV numbers follow the format 756.XXXX.XXXX.XX
	where the last 2 digits include a check digit (EAN-13 algorithm).

	Args:
		avs_number: String in format "756.XXXX.XXXX.XX".

	Returns:
		True if valid, False otherwise.
	"""
	if not avs_number:
		return False

	# Remove dots and spaces
	cleaned = avs_number.replace(".", "").replace(" ", "")

	# Must be exactly 13 digits
	if not re.match(r"^\d{13}$", cleaned):
		return False

	# Must start with 756
	if not cleaned.startswith("756"):
		return False

	# EAN-13 check digit validation
	digits = [int(d) for d in cleaned]
	total = 0
	for i in range(12):
		weight = 1 if i % 2 == 0 else 3
		total += digits[i] * weight

	check_digit = (10 - (total % 10)) % 10

	return digits[12] == check_digit


def validate_uid_bfs(uid):
	"""Validate UID-BFS format (CHE-XXX.XXX.XXX).

	Args:
		uid: UID string.

	Returns:
		True if valid format, False otherwise.
	"""
	if not uid:
		return False

	# Accept formats: CHE-XXX.XXX.XXX or CHEXXXXXXXXXXX
	cleaned = uid.replace("-", "").replace(".", "").replace(" ", "").upper()

	if not cleaned.startswith("CHE"):
		return False

	# CHE followed by 9 digits
	digits_part = cleaned[3:]
	return bool(re.match(r"^\d{9}$", digits_part))


def get_validation_summary(results):
	"""Summarize validation results.

	Args:
		results: list of ValidationResult.

	Returns:
		dict with error_count, warning_count, info_count, has_errors, text_summary.
	"""
	errors = [r for r in results if r.level == "error"]
	warnings = [r for r in results if r.level == "warning"]
	infos = [r for r in results if r.level == "info"]

	company = _("Company")
	lines = []
	if errors:
		lines.append(_("ERRORS ({0}):").format(len(errors)))
		for r in errors:
			prefix = f"  [{r.employee}]" if r.employee else f"  [{company}]"
			lines.append(f"{prefix} {r.message}")

	if warnings:
		lines.append("\n" + _("WARNINGS ({0}):").format(len(warnings)))
		for r in warnings:
			prefix = f"  [{r.employee}]" if r.employee else f"  [{company}]"
			lines.append(f"{prefix} {r.message}")

	if not errors and not warnings:
		lines.append(_("All validations passed."))

	return {
		"error_count": len(errors),
		"warning_count": len(warnings),
		"info_count": len(infos),
		"has_errors": len(errors) > 0,
		"text_summary": "\n".join(lines),
	}


def validate_ema_notification(employee_doc, event_type, event_date):
	"""Validate an EMA notification before export.

	Args:
		employee_doc: dict-like with employee fields.
		event_type: "Eintritt", "Mutation", or "Austritt".
		event_date: Date of the event.

	Returns:
		list of ValidationResult.
	"""
	results = []
	emp_name = employee_doc.get("name") or employee_doc.get("employee") or "Unknown"

	# Reuse standard employee validation
	results.extend(_validate_employee(employee_doc))

	# Event type validation
	valid_types = ("Eintritt", "Mutation", "Austritt")
	if event_type not in valid_types:
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				field_name="event_type",
				message=_("Invalid event type: {0}. Must be one of {1}.").format(
					event_type, ", ".join(valid_types)
				),
			)
		)

	# Event date validation
	if not event_date:
		results.append(
			ValidationResult(
				level="error",
				employee=emp_name,
				field_name="event_date",
				message=_("Event date is required."),
			)
		)

	# Eintritt: entry date should be set
	if event_type == "Eintritt":
		entry = employee_doc.get("ch_entry_date") or employee_doc.get("date_of_joining")
		if not entry:
			results.append(
				ValidationResult(
					level="warning",
					employee=emp_name,
					field_name="ch_entry_date",
					message=_("Entry date not set on employee for Eintritt notification."),
				)
			)

	# Austritt: exit date should be set
	if event_type == "Austritt":
		exit_date = employee_doc.get("ch_exit_date") or employee_doc.get("relieving_date")
		if not exit_date:
			results.append(
				ValidationResult(
					level="warning",
					employee=emp_name,
					field_name="ch_exit_date",
					message=_("Exit date not set on employee for Austritt notification."),
				)
			)

	return results
