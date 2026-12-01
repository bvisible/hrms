# //// Neoffice — added file (no upstream equivalent): the vacation pay of a person paid by the hour, credited with
# //// each salary and paid when taken (vacation_credit.py), pinned by the amounts of a real payslip.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""An apprentice of a Vaud construction company, paid 6.- an hour, April 2026: 901.50 of hourly pay in the vacation
base (hours worked, school, a public holiday, the salary kept during an accident), 13 % credited, 117.20; the 34
hours of vacation he took are paid 204.- from the credit; the balance goes from 205.15 to 118.35. Every contribution
of that slip is computed on 1'018.70: 901.50 and the credit, never the 204.- paid."""

import unittest

import frappe
from frappe.utils import flt

from hrms.regional.switzerland import vacation_credit as vc
from hrms.regional.switzerland.test_payroll_hooks import (
	HOURLY_COMPONENT,
	MONTHLY_COMPONENT,
	SwissPayrollHookCase,
	_ensure_component,
	_ensure_wage_type,
)

CN_TABLE = [
	{"age_to": 20, "percent": 13.0},
	{"age_from": 20, "age_to": 50, "percent": 10.6},
	{"age_from": 50, "percent": 13.0},
]
CREDIT, PAYMENT = "Vacation Pay Credited", "Vacation Pay From the Credit"


class TestTheRules(unittest.TestCase):
	def test_the_rate_by_age(self):
		self.assertEqual(vc.rate_from_table(CN_TABLE, 18), 13.0)
		self.assertEqual(vc.rate_from_table(CN_TABLE, 30), 10.6)
		self.assertEqual(vc.rate_from_table(CN_TABLE, 50), 13.0)
		self.assertIsNone(vc.rate_from_table(CN_TABLE, None))

	def test_the_base_leaves_the_vacation_pay_out(self):
		rows = [
			{"amount": 340.50, "code": "1005", "in_vacation_base": 1},
			{"amount": 102.00, "code": "1161", "in_vacation_base": 1},
			{"amount": 459.00, "code": "1300", "in_vacation_base": 1},
			{"amount": 204.00, "code": "1167", "in_vacation_base": 0},
			{"amount": 93.60, "code": "6000", "in_vacation_base": 0},
		]
		self.assertEqual(vc.vacation_base(rows), 901.50)

	def test_the_month_of_the_payslip(self):
		result = vc.compute(13, vc.CREDITED, 901.50, 205.15, 204.00, exiting=False)
		self.assertEqual((result["credited"], result["paid"], result["balance"]), (117.20, 204.00, 118.35))

	def test_what_is_left_is_paid_at_the_exit(self):
		result = vc.compute(13, vc.CREDITED, 901.50, 205.15, 204.00, exiting=True)
		self.assertEqual((result["paid_at_exit"], result["balance"]), (118.35, 0.0))

	def test_paid_with_each_salary(self):
		result = vc.compute(13, vc.WITH_EACH_SALARY, 901.50, 0, 0, exiting=False)
		self.assertEqual((result["with_salary"], result["credited"]), (117.20, 0.0))

	def test_no_rate_no_line(self):
		self.assertIsNone(vc.compute(None, vc.CREDITED, 901.50, 0, 0, exiting=False))


class TestTheSlip(SwissPayrollHookCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.has_column("Salary Slip", vc.SLIP_FIELD) or not frappe.db.has_column(
			"Employee", vc.EMPLOYEE_PERCENT
		):
			from hrms.regional.switzerland.setup import make_custom_fields

			make_custom_fields()
		frappe.db.set_value("Swiss Wage Type", cls.wage_type_hourly, "included_in_vacation_base", 1)
		for code, name, component, bases_only in (
			("1166", "Indemnité de vacances créditée", CREDIT, 1),
			("1167", "Paiement des vacances créditées", PAYMENT, 0),
		):
			wage_type = _ensure_wage_type(code, name)
			_ensure_component(component, "Earning", wage_type=wage_type, subject_to=bases_only)
			frappe.db.set_value(
				"Salary Component",
				component,
				{
					"ch_wage_type_code": code,
					"ch_bases_only": bases_only,
					"do_not_include_in_total": bases_only,
					"depends_on_payment_days": 0,
				},
				update_modified=False,
			)

	def setUp(self):
		self._percent(13)

	def tearDown(self):
		self._percent(0)

	def _percent(self, percent):
		# 0 is « no rate of his own » (a Percent field is never null): the labour agreement's then.
		frappe.db.set_value("Employee", self.employee, vc.EMPLOYEE_PERCENT, percent, update_modified=False)
		frappe.clear_document_cache("Employee", self.employee)

	def _slip(self, earnings, vacation_taken=0):
		from hrms.regional.switzerland.payroll_hooks import update_swiss_social_contributions

		slip = self._make_slip(earnings)
		if vacation_taken:
			row = slip.append("earnings", {})
			row.salary_component = PAYMENT
			row.additional_salary = "_Test vacation taken"
			row.default_amount = row.amount = vacation_taken
		update_swiss_social_contributions(slip, "validate")
		return slip

	def _earning(self, slip, component):
		return sum(flt(r.amount, 2) for r in slip.earnings if r.salary_component == component)

	def test_the_credit_raises_every_contribution_without_being_paid(self):
		slip = self._slip([(HOURLY_COMPONENT, 901.50)])
		self.assertEqual(self._earning(slip, CREDIT), 117.20)
		self.assertEqual(flt(slip.gross_pay, 2), 901.50)
		self.assertEqual(self._amount(slip, "AVS/AI/APG Employee"), 54.00)  # 5.3 % of 1'018.70
		self.assertEqual(vc.stored(slip)["balance"], 117.20)

	def test_the_vacation_taken_is_paid_from_the_credit_and_raises_nothing(self):
		slip = self._slip([(HOURLY_COMPONENT, 901.50)], vacation_taken=204.00)
		self.assertEqual(flt(slip.gross_pay, 2), 1105.50)
		self.assertEqual(self._amount(slip, "AVS/AI/APG Employee"), 54.00)
		self.assertEqual(vc.stored(slip)["balance"], -86.80)

	def test_a_monthly_salary_gets_no_credit(self):
		slip = self._slip([(MONTHLY_COMPONENT, 5000)])
		self.assertEqual(self._earning(slip, CREDIT), 0)

	def test_without_a_rate_nothing_changes(self):
		self._percent(0)
		slip = self._slip([(HOURLY_COMPONENT, 901.50)])
		self.assertEqual(self._earning(slip, CREDIT), 0)
		self.assertEqual(self._amount(slip, "AVS/AI/APG Employee"), 47.80)  # 5.3 % of 901.50
