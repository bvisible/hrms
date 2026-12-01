# //// Neoffice — added file (no upstream equivalent): the Other Contributions of a Swiss configuration, pinned
# //// by the amounts a real payslip of a Vaud construction company deducts (additional_contributions.py).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The amounts below are those of two payslips of April 2026 of a construction company of the canton of Vaud, made
by its former payroll software: a worker paid by the month (AVS base 5'529.30) and an apprentice paid by the hour
(AVS base 1'018.70). The rates are the published ones of 2026: the branch retirement fund's transition pension
(employee 2.02 %, employer 4.05 %), the professional solidarity contribution (employee 1 %) with the employer's
contribution for the next generation (0.40 %), the canton's family benefits (0.09 % each)."""

import unittest

import frappe
from frappe.utils import flt

from hrms.regional.switzerland import additional_contributions as ac
from hrms.regional.switzerland.test_payroll_hooks import (
	MONTHLY_COMPONENT,
	SwissPayrollHookCase,
	_ensure_component,
)

RT_EE, RT_ER = "Early Retirement Contribution Employee", "Early Retirement Contribution Employer"
PRO_EE, PRO_ER = "Professional Contribution Employee", "Professional Contribution Employer"
FAM_EE, FAM_ER = "Family Supplementary Benefits Employee", "Family Supplementary Benefits Employer"

ROWS_2026 = [
	{
		"idx": 1,
		"employee_component": RT_EE,
		"rate_employee": 2.02,
		"employer_component": RT_ER,
		"rate_employer": 4.05,
		"base": "AVS",
		"valid_from": "2026-01-01",
		"valid_to": "2026-12-31",
		"from_age": 18,
		"until_reference_age": 1,
	},
	{
		"idx": 2,
		"employee_component": RT_EE,
		"rate_employee": 2.12,
		"employer_component": RT_ER,
		"rate_employer": 4.40,
		"base": "AVS",
		"valid_from": "2027-01-01",
		"valid_to": "2027-12-31",
		"from_age": 18,
		"until_reference_age": 1,
	},
	{
		"idx": 3,
		"employee_component": PRO_EE,
		"rate_employee": 1.0,
		"employer_component": PRO_ER,
		"rate_employer": 0.40,
		"base": "AVS",
		"valid_from": "2026-01-01",
	},
	{
		"idx": 4,
		"employee_component": FAM_EE,
		"rate_employee": 0.09,
		"employer_component": FAM_ER,
		"rate_employer": 0.09,
		"base": "AVS",
		"valid_from": "2026-01-01",
	},
]
WORKER = {"calendar_age": 41, "past_reference_age": False, "labour_agreement": None}
APRIL = ("2026-04-01", "2026-04-30")


def _amounts(result):
	return {component: entry["amount"] for component, entry in result.items()}


class TestTheAmountsOfARealPayslip(unittest.TestCase):
	def test_the_monthly_worker(self):
		result = ac.compute(ROWS_2026, {"avs_base": 5529.30}, *APRIL, WORKER)
		self.assertEqual(
			_amounts(result),
			{RT_EE: 111.70, RT_ER: 223.95, PRO_EE: 55.30, PRO_ER: 22.10, FAM_EE: 5.00, FAM_ER: 5.00},
		)
		self.assertEqual(result[RT_EE]["base"], 5529.30)
		self.assertEqual(result[RT_EE]["rate"], 2.02)

	def test_the_hourly_apprentice(self):
		apprentice = {"calendar_age": 18, "past_reference_age": False, "labour_agreement": None}
		result = ac.compute(ROWS_2026, {"avs_base": 1018.70}, *APRIL, apprentice)
		self.assertEqual(_amounts(result)[RT_EE], 20.60)
		self.assertEqual(_amounts(result)[PRO_EE], 10.20)
		self.assertEqual(_amounts(result)[FAM_EE], 0.90)


class TestWhoAndWhen(unittest.TestCase):
	def test_the_rate_of_the_year_of_the_period(self):
		result = ac.compute(ROWS_2026, {"avs_base": 5000}, "2027-03-01", "2027-03-31", WORKER)
		self.assertEqual(_amounts(result)[RT_EE], 106.00)  # 2.12 %
		self.assertEqual(_amounts(result)[RT_ER], 220.00)  # 4.40 %

	def test_not_before_the_year_of_eighteen(self):
		seventeen = {"calendar_age": 17, "past_reference_age": False, "labour_agreement": None}
		result = _amounts(ac.compute(ROWS_2026, {"avs_base": 1000}, *APRIL, seventeen))
		self.assertEqual((result[RT_EE], result[RT_ER]), (0.0, 0.0))
		self.assertEqual(result[PRO_EE], 10.00)  # no age set on that row

	def test_nothing_past_the_reference_age_when_the_row_says_so(self):
		pensioner = {"calendar_age": 66, "past_reference_age": True, "labour_agreement": None}
		result = _amounts(ac.compute(ROWS_2026, {"avs_base": 3600}, *APRIL, pensioner))
		self.assertEqual(result[RT_EE], 0.0)
		self.assertEqual(result[FAM_EE], 3.25)  # on the AVS base, the pensioner's exemption already taken off

	def test_only_the_employees_of_the_agreement(self):
		rows = [{**ROWS_2026[2], "labour_agreement": "_Test CN"}]
		office = {"calendar_age": 40, "past_reference_age": False, "labour_agreement": None}
		site = {**office, "labour_agreement": "_Test CN"}
		self.assertEqual(_amounts(ac.compute(rows, {"avs_base": 5000}, *APRIL, office))[PRO_EE], 0.0)
		self.assertEqual(_amounts(ac.compute(rows, {"avs_base": 5000}, *APRIL, site))[PRO_EE], 50.00)

	def test_the_ceiling_is_cumulated_over_the_year(self):
		rows = [{**ROWS_2026[2], "ceiling": "LAA Ceiling"}]
		# January: 15'000 earned, 12'350 insurable (148'200 x 30 / 360).
		january = ac.compute(
			rows, {"avs_base": 15000}, "2026-01-01", "2026-01-31", WORKER, {"avs": 0}, (0, 30), 148200
		)
		self.assertEqual(january[PRO_EE]["amount"], 123.50)
		# February: 10'000 more. 25'000 earned, 24'700 insurable over two months, 12'350 already insured: the
		# 2'650 January could not insure fill the room February adds (Swissdec guidelines 7.12.3).
		february = ac.compute(
			rows, {"avs_base": 10000}, "2026-02-01", "2026-02-28", WORKER, {"avs": 15000}, (30, 30), 148200
		)
		self.assertEqual(february[PRO_EE]["amount"], 123.50)

	def test_two_rows_of_the_same_component_over_the_same_days_are_refused(self):
		self.assertIsNone(ac.check_overlaps(ROWS_2026))
		overlapping = [*ROWS_2026, {**ROWS_2026[0], "idx": 5, "valid_from": "2026-06-01", "valid_to": None}]
		self.assertIn("5", ac.check_overlaps(overlapping))


class TestTheSlip(SwissPayrollHookCase):
	"""The hook, on a slip: the rows charge their components, and a configuration without rows changes nothing."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for name in (RT_EE, PRO_EE, FAM_EE):
			_ensure_component(name, "Deduction", subject_to=0)
		for name in (RT_ER, PRO_ER, FAM_ER):
			_ensure_component(name, "Deduction", subject_to=0)
			frappe.db.set_value(
				"Salary Component",
				name,
				{"do_not_include_in_total": 1, "is_employer_contribution": 1},
				update_modified=False,
			)

	def _rows(self, rows):
		config = frappe.get_doc("Swiss Social Insurance Config", self.config)
		config.set("additional_contributions", [{k: v for k, v in r.items() if k != "idx"} for r in rows])
		config.save(ignore_permissions=True)

	def tearDown(self):
		self._rows([])

	def _slip_of(self, earnings):
		from hrms.regional.switzerland.payroll_hooks import update_swiss_social_contributions

		slip = self._make_slip(earnings)
		update_swiss_social_contributions(slip, "validate")
		return slip

	def test_the_rows_charge_the_slip_and_the_net(self):
		year = frappe.utils.getdate().year
		self._rows([{**row, "valid_from": f"{year}-01-01", "valid_to": None} for row in ROWS_2026[2:]])
		slip = self._slip_of([(MONTHLY_COMPONENT, 5529.30)])
		self.assertEqual(self._amount(slip, PRO_EE), 55.30)
		self.assertEqual(self._amount(slip, PRO_ER), 22.10)
		self.assertEqual(self._amount(slip, FAM_EE), 5.00)
		employee_shares = sum(flt(r.amount) for r in slip.deductions if not r.do_not_include_in_total)
		self.assertAlmostEqual(flt(slip.total_deduction, 2), flt(employee_shares, 2), places=2)
		self.assertNotIn(
			PRO_ER, [r.salary_component for r in slip.deductions if not r.do_not_include_in_total]
		)

	def test_a_configuration_without_rows_changes_nothing(self):
		slip = self._slip_of([(MONTHLY_COMPONENT, 5529.30)])
		self.assertFalse(
			{RT_EE, RT_ER, PRO_EE, PRO_ER, FAM_EE, FAM_ER} & {r.salary_component for r in slip.deductions}
		)


class TestTheConfigurationForm(unittest.TestCase):
	"""The form sends its defaults as text: a new configuration saved from it died on '50' < 50 (screen test,
	2026-12-01), and the rates of the Other Contributions had no bounds."""

	def _config(self, **values):
		return frappe.get_doc({"doctype": "Swiss Social Insurance Config", **values})

	def test_rates_sent_as_text_by_the_form_are_read_as_numbers(self):
		doc = self._config(lpp_employer_share_pct="50", avs_rate_employee="5.3", ac_rate_employee="1.1")
		doc.validate_lpp_employer_share()
		doc.validate_rates()

	def test_a_rate_of_an_other_contribution_out_of_0_to_100_is_refused(self):
		for rate in (150, -5):
			doc = self._config(
				additional_contributions=[
					{"employee_component": PRO_EE, "rate_employee": rate, "base": "AVS"}
				]
			)
			with self.assertRaises(frappe.ValidationError):
				doc.validate_additional_contributions()

	def test_an_end_before_the_start_is_refused(self):
		doc = self._config(
			additional_contributions=[
				{
					"employee_component": PRO_EE,
					"rate_employee": 1,
					"valid_from": "2026-06-01",
					"valid_to": "2026-01-31",
				}
			]
		)
		with self.assertRaises(frappe.ValidationError):
			doc.validate_additional_contributions()
