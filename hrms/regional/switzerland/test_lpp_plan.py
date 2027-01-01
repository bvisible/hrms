# //// Neoffice — added file (no upstream equivalent): LPP by the plan of the employee's category in the pension
# //// fund's regulations (payroll_hooks._update_lpp_plan), pinned by the amounts of a real payslip.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""A construction branch's pension fund insures the AVS salary without coordination: 5.5 % employee and 5.5 %
employer for its workers and its apprentices, 5 % and 6 % for its foremen. A worker paid 5'529.30 subject to LPP
deducts 304.10, an apprentice paid 1'018.70 deducts 56.05 (two payslips of April 2026 of a Vaud construction
company). Without an LPP code, the legal minimum on the coordinated salary is unchanged: 166.20 for the worker."""

import frappe

from hrms.regional.switzerland.test_payroll_hooks import MONTHLY_COMPONENT, SwissPayrollHookCase

LPP_EE, LPP_ER = "LPP/BVG Employee", "LPP/BVG Employer"
PLAN = [
	{"insurance": "LPP", "solution_code": "E1", "rate_employee_male": 5.5, "rate_employer_male": 5.5},
	{"insurance": "LPP", "solution_code": "A1", "rate_employee_male": 5.5, "rate_employer_male": 5.5},
	{"insurance": "LPP", "solution_code": "C1", "rate_employee_male": 5.0, "rate_employer_male": 6.0},
]


class TestLppPlan(SwissPayrollHookCase):
	slip_year = 2026  # the payslips are of April 2026: the legal minimum follows the limits of the year

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.has_column("Employee", "ch_lpp_code"):
			from hrms.regional.switzerland.setup import make_custom_fields

			make_custom_fields()
		config = frappe.get_doc("Swiss Social Insurance Config", cls.config)
		config.set("insurance_solutions", PLAN)
		config.save(ignore_permissions=True)

	def tearDown(self):
		self._code(None)

	def _code(self, code):
		frappe.db.set_value("Employee", self.employee, "ch_lpp_code", code, update_modified=False)
		frappe.clear_document_cache("Employee", self.employee)

	def _slip(self, earning):
		from hrms.regional.switzerland.payroll_hooks import update_swiss_social_contributions

		slip = self._make_slip([(MONTHLY_COMPONENT, earning)])
		update_swiss_social_contributions(slip, "validate")
		return slip

	def test_a_worker_of_the_plan(self):
		self._code("E1")
		slip = self._slip(5529.30)
		self.assertEqual((self._amount(slip, LPP_EE), self._amount(slip, LPP_ER)), (304.10, 304.10))

	def test_an_apprentice_of_the_plan(self):
		self._code("A1")
		slip = self._slip(1018.70)
		self.assertEqual(self._amount(slip, LPP_EE), 56.05)

	def test_a_foreman_has_his_own_rates(self):
		self._code("C1")
		slip = self._slip(6000)
		self.assertEqual((self._amount(slip, LPP_EE), self._amount(slip, LPP_ER)), (300.00, 360.00))

	def test_without_a_code_the_legal_minimum_is_unchanged(self):
		slip = self._slip(5529.30)
		self.assertEqual(self._amount(slip, LPP_EE), 166.20)

	def test_category_zero_is_not_insured(self):
		self._code("E0")
		slip = self._slip(5529.30)
		self.assertFalse(self._amount(slip, LPP_EE))

	def test_a_code_the_plan_does_not_know_stops_the_slip(self):
		self._code("Z1")
		with self.assertRaises(frappe.ValidationError):
			self._slip(5529.30)
