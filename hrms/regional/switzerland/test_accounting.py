# //// Neoffice — added file (no upstream equivalent): tests of the Swiss payroll accounting.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The salary journal entry and its payment (accounting.py)."""

import calendar
import unittest
from datetime import date
from unittest.mock import patch

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase, change_settings
from frappe.utils import flt

from erpnext.accounts.utils import get_fiscal_year

from hrms.regional.switzerland import monthly_cycle, payment_file
from hrms.regional.switzerland.accounting import (
	BOOKING_CHARGES,
	BOOKING_LIABILITY,
	accrual_lines,
	earning_role,
	employer_contribution_entries,
	insurance_of,
	is_third_party_allowance,
	outside_the_net,
	pick_account,
	post_payroll_accrual,
	provision_lines,
)

# The payroll accounts of a real Swiss SME chart (a test company on osiris), duplicates included.
CHART = [
	{"name": "1020 - Banque - T", "root_type": "Asset", "account_type": "Bank"},
	{"name": "1091 - Compte d'attente pour salaires - T", "root_type": "Asset"},
	{"name": "1095 - Compte d'attente pour les réception de paiements - T", "root_type": "Asset"},
	{
		"name": "2270 - Compte courant Institutions de prévoyance professionnelle - T",
		"root_type": "Liability",
	},
	{"name": "2271 - Compte courant AVS, AI, APG, AC - T", "root_type": "Liability"},
	{"name": "2272 - Compte courant Caisse d'allocations familiales (CAF) - T", "root_type": "Liability"},
	{"name": "2273 - Compte courant Assurance-accidents - T", "root_type": "Liability"},
	{
		"name": "2274 - Compte courant Assurance maladie (indemnité journalière maladie) - T",
		"root_type": "Liability",
	},
	{"name": "2279 - Compte courant Impôt à la source - T", "root_type": "Liability"},
	{"name": "5000 - Salaires - T", "root_type": "Expense"},
	{"name": "5009 - prestations de tiers - T", "root_type": "Expense"},
	{"name": "5700 - AVS, AI, APG, AC - T", "root_type": "Expense"},
	{"name": "5710 - Caisse d'allocations familiales (CAF) - T", "root_type": "Expense"},
	{"name": "5720 - Prévoyance professionnelle - T", "root_type": "Expense"},
	{"name": "5730 - Assurance-accidents - T", "root_type": "Expense"},
	{"name": "5740 - Assurance maladie (indemnité journalière maladie) - T", "root_type": "Expense"},
	{"name": "5770 - AVS, AI, APG, AC - T", "root_type": "Expense"},
	{"name": "5779 - Impôts à la source - T", "root_type": "Expense"},
]
for _row in CHART:
	_row["account_name"] = _row["name"].split(" - ", 1)[1].rsplit(" - ", 1)[0]


class TestRoles(unittest.TestCase):
	def test_deductions_by_swissdec_wage_type(self):
		for code, expected in (
			("5010", "avs"),
			("5021", "avs"),
			("5024", "caf"),
			("5027", "caf"),
			("5031", "accident"),
			("5047", "accident"),
			("5050", "sickness"),
			("5054", "lpp"),
			("5055", "lpp"),
			("5060", "source_tax"),
		):
			self.assertEqual(insurance_of(code, "whatever"), expected, code)

	def test_our_components_without_a_wage_type(self):
		self.assertEqual(insurance_of(None, "AVS Administrative Fees Employer"), "avs")
		self.assertEqual(insurance_of(None, "Family Allowances Employer"), "caf")
		self.assertEqual(insurance_of("", "LAAC Employer"), "accident")
		self.assertEqual(insurance_of(None, "Source Tax Employee"), "source_tax")
		self.assertIsNone(insurance_of(None, "Salary advance"))

	def test_earnings(self):
		self.assertEqual(earning_role("1000"), "salaries")
		self.assertEqual(earning_role("1200"), "salaries")
		self.assertEqual(earning_role(None), "salaries")
		self.assertEqual(earning_role("3000"), "liability_caf")  # paid for the fund
		self.assertIsNone(earning_role("6000"))  # an expense: the company's call


class TestPickAccount(unittest.TestCase):
	def test_the_sme_chart(self):
		picks = {
			role: pick_account(CHART, role)
			for role in (
				"salaries",
				"charge_avs",
				"charge_caf",
				"charge_lpp",
				"charge_accident",
				"charge_sickness",
				"liability_avs",
				"liability_caf",
				"liability_lpp",
				"liability_accident",
				"liability_sickness",
				"liability_source_tax",
				"payroll_payable",
			)
		}
		self.assertEqual(picks["salaries"], "5000 - Salaires - T")
		self.assertEqual(picks["charge_avs"], "5700 - AVS, AI, APG, AC - T")  # not the 5770 duplicate
		self.assertEqual(picks["charge_caf"], "5710 - Caisse d'allocations familiales (CAF) - T")
		self.assertEqual(picks["charge_lpp"], "5720 - Prévoyance professionnelle - T")
		self.assertEqual(picks["charge_accident"], "5730 - Assurance-accidents - T")
		self.assertEqual(
			picks["charge_sickness"], "5740 - Assurance maladie (indemnité journalière maladie) - T"
		)
		self.assertEqual(picks["liability_avs"], "2271 - Compte courant AVS, AI, APG, AC - T")
		self.assertEqual(
			picks["liability_lpp"], "2270 - Compte courant Institutions de prévoyance professionnelle - T"
		)
		self.assertEqual(picks["liability_source_tax"], "2279 - Compte courant Impôt à la source - T")
		self.assertEqual(picks["payroll_payable"], "1091 - Compte d'attente pour salaires - T")

	def test_a_chart_that_numbers_the_charges_otherwise(self):
		"""The other romande variant: 5710 LPP, 5740 CAF — the wording decides, not the number."""
		chart = [
			{
				"name": "5710 - Prévoyance professionnelle - V",
				"account_name": "Prévoyance professionnelle",
				"root_type": "Expense",
			},
			{
				"name": "5740 - Allocations familiales - V",
				"account_name": "Allocations familiales",
				"root_type": "Expense",
			},
		]
		self.assertEqual(pick_account(chart, "charge_lpp"), "5710 - Prévoyance professionnelle - V")
		self.assertEqual(pick_account(chart, "charge_caf"), "5740 - Allocations familiales - V")

	def test_a_payroll_payable_account_with_a_type_is_refused(self):
		"""HRMS refuses a payroll payable account that carries an account type."""
		chart = [
			{
				"name": "1091 - Salaires - W",
				"account_name": "Salaires",
				"root_type": "Asset",
				"account_type": "Payable",
			}
		]
		self.assertIsNone(pick_account(chart, "payroll_payable"))

	def test_nothing_fits(self):
		self.assertIsNone(pick_account([], "salaries"))


def _row(parentfield, component, amount, account=None, expense=None, employer=0, dnit=0, dnia=0):
	return {
		"parentfield": parentfield,
		"salary_component": component,
		"amount": amount,
		"account": account,
		"expense_account": expense,
		"is_employer_contribution": employer,
		"do_not_include_in_total": dnit,
		"do_not_include_in_accounts": dnia,
	}


class TestAccrualLines(unittest.TestCase):
	def _slip(self):
		"""A real January 2027 slip of the test company: 8'125 gross, 6'865.90 net."""
		return [
			_row("earnings", "Salaire mensuel", 7500, "5000"),
			_row("earnings", "13th Month Salary", 625, "5000"),
			_row("deductions", "AVS/AI/APG Employee", 430.65, "2271"),
			_row("deductions", "AVS/AI/APG Employer", 430.65, "2271", "5700", employer=1, dnit=1),
			_row("deductions", "AC/ALV Employee", 89.40, "2271"),
			_row("deductions", "AC/ALV Employer", 89.40, "2271", "5700", employer=1, dnit=1),
			_row("deductions", "IJM/KTG Employee", 40.65, "2274"),
			_row("deductions", "LAA Non-Professional Employee", 65.00, "2273"),
			_row("deductions", "LPP/BVG Employee", 267.75, "2270"),
			_row("deductions", "LPP/BVG Employer", 267.75, "2270", "5720", employer=1, dnit=1),
			_row("deductions", "Source Tax Employee", 365.65, "2279"),
		]

	def test_a_real_slip(self):
		balances, payable, problems, skipped = accrual_lines(self._slip(), [6865.90])
		self.assertEqual(problems, [])
		self.assertEqual(payable, 6865.90)
		self.assertEqual(balances["5000"], 8125.00)  # gross debited
		self.assertEqual(balances["5700"], 520.05)  # employer AVS + AC charge
		self.assertEqual(balances["5720"], 267.75)
		self.assertEqual(balances["2271"], -(430.65 + 430.65 + 89.40 + 89.40))  # both parts owed
		self.assertEqual(balances["2279"], -365.65)
		# Balanced: debits = credits once the net is credited to the transit account.
		self.assertAlmostEqual(sum(balances.values()) - payable, 0, places=2)

	def test_the_net_must_be_the_slips_net(self):
		_b, _p, problems, _s = accrual_lines(self._slip(), [6865.95])
		self.assertEqual(len(problems), 1)

	def test_a_missing_account_is_named(self):
		rows = self._slip()
		rows[2]["account"] = None
		_b, _p, problems, _s = accrual_lines(rows, [6865.90])
		self.assertTrue(any("AVS/AI/APG Employee" in p for p in problems))

	def test_an_employer_contribution_needs_its_charge(self):
		rows = self._slip()
		rows[3]["expense_account"] = None
		_b, _p, problems, _s = accrual_lines(rows, [6865.90])
		self.assertTrue(any("AVS/AI/APG Employer" in p for p in problems))

	def test_an_unpaid_earning_is_not_booked(self):
		rows = [*self._slip(), _row("earnings", "Private use of the company car", 300, "5000", dnit=1)]
		balances, payable, problems, skipped = accrual_lines(rows, [6865.90])
		self.assertEqual(problems, [])
		self.assertEqual(skipped, ["Private use of the company car"])
		self.assertEqual(balances["5000"], 8125.00)

	def test_a_row_left_out_of_accounts(self):
		rows = [*self._slip(), _row("deductions", "Memo", 50, None, dnia=1)]
		_b, _p, problems, _s = accrual_lines(rows, [6865.90])
		self.assertEqual(problems, [])

	# //// Neoffice — the second booking method Swiss SMEs use (2026-09-23).
	def _slip_with_employee_charges(self):
		charges = {
			"AVS/AI/APG Employee": "5700",
			"AC/ALV Employee": "5700",
			"IJM/KTG Employee": "5740",
			"LAA Non-Professional Employee": "5730",
			"LPP/BVG Employee": "5720",
		}
		rows = self._slip()
		for row in rows:
			row["expense_account"] = charges.get(row["salary_component"], row["expense_account"])
		return rows

	def test_the_social_charges_method(self):
		"""Employee contributions credited to the charges, employer ones left to the invoices."""
		balances, payable, problems, _s = accrual_lines(
			self._slip_with_employee_charges(), [6865.90], BOOKING_CHARGES
		)
		self.assertEqual(problems, [])
		self.assertEqual(payable, 6865.90)
		self.assertEqual(balances["5000"], 8125.00)
		self.assertEqual(balances["5700"], -(430.65 + 89.40))  # the employee part, credited
		self.assertEqual(balances["5720"], -267.75)
		self.assertEqual(balances["5730"], -65.00)
		self.assertEqual(balances["5740"], -40.65)
		self.assertEqual(balances["2279"], -365.65)  # source tax stays a liability to the canton
		self.assertNotIn("2270", balances)  # nothing owed monthly: the invoices settle it
		self.assertNotIn("2271", balances)
		self.assertAlmostEqual(sum(balances.values()) - payable, 0, places=2)

	# //// Neoffice — third-party allowances as a receivable from the insurers (2026-09-23).
	def test_third_party_allowances_booked_as_a_receivable(self):
		"""APG 550 advanced, taken back by the correction: 5000 bears 6'450, the fund owes 550."""
		rows = [
			{**_row("earnings", "Salaire mensuel", 7000, "5000"), "ch_wage_type_code": "1000"},
			{**_row("earnings", "APG Allowance", 550, "5000"), "ch_wage_type_code": "2000"},
			{**_row("earnings", "Correction", -550, "5000"), "ch_wage_type_code": "2050"},
		]
		balances, payable, problems, _s = accrual_lines(rows, [7000], third_party_account="1180")
		self.assertEqual(problems, [])
		self.assertEqual(balances, {"5000": 6450.0, "1180": 550.0})
		self.assertEqual(payable, 7000)

	def test_third_party_allowances_with_the_salaries_by_default(self):
		rows = [
			{**_row("earnings", "Salaire mensuel", 7000, "5000"), "ch_wage_type_code": "1000"},
			{**_row("earnings", "APG Allowance", 550, "5000"), "ch_wage_type_code": "2000"},
			{**_row("earnings", "Correction", -550, "5000"), "ch_wage_type_code": "2050"},
		]
		balances, _p, _pr, _s = accrual_lines(rows, [7000])
		self.assertEqual(balances, {"5000": 7000.0})

	def test_which_wage_types_are_third_party_allowances(self):
		for code in ("2000", "2020", "2025", "2030", "2035", "2040", "2070"):
			self.assertTrue(is_third_party_allowance(code), code)
		for code in ("1000", "2050", "2060", "2065", "2075", "3000", None, ""):
			self.assertFalse(is_third_party_allowance(code), code)

	def test_the_social_charges_method_needs_the_charge_of_an_employee_contribution(self):
		_b, _p, problems, _s = accrual_lines(self._slip(), [6865.90], BOOKING_CHARGES)
		self.assertTrue(any("AVS/AI/APG Employee" in p for p in problems))
		self.assertFalse(any("Source Tax" in p for p in problems))


EXPENSE = {"13th Month Salary": "5005 - 13e salaire - T"}
PROVISION = "2350 - Provision 13e salaire - T"


class TestExtraSalaryProvision(unittest.TestCase):
	"""The 13th accrued month by month against a provision, released when paid."""

	def test_a_month_accrues_the_payment_month_releases(self):
		may = [
			{
				"extra_salary": "13th",
				"schedule": "Annual",
				"component": "13th Month Salary",
				"accrued": 625,
				"paid": 0,
			}
		]
		lines, missing = provision_lines(may, EXPENSE, PROVISION)
		self.assertEqual((lines, missing), ({"5005 - 13e salaire - T": 625, PROVISION: -625}, []))
		# December: its own accrual, and the year's 7'500 paid releases the provision.
		december = [
			{
				"extra_salary": "13th",
				"schedule": "Annual",
				"component": "13th Month Salary",
				"accrued": 625,
				"paid": 7500,
			}
		]
		lines, _missing = provision_lines(december, EXPENSE, PROVISION)
		self.assertEqual(lines, {"5005 - 13e salaire - T": -6875, PROVISION: 6875})

	def test_monthly_is_not_provisioned_and_a_missing_account_is_said(self):
		monthly = [
			{
				"extra_salary": "13th",
				"schedule": "Monthly",
				"component": "13th Month Salary",
				"accrued": 625,
				"paid": 625,
			}
		]
		self.assertEqual(provision_lines(monthly, EXPENSE, PROVISION), ({}, []))
		annual = [
			{
				"extra_salary": "14th",
				"schedule": "Annual",
				"component": "14th Month Salary",
				"accrued": 300,
				"paid": 0,
			}
		]
		self.assertEqual(provision_lines(annual, EXPENSE, PROVISION), ({}, ["14th Month Salary"]))


def _hr_manager():
	"""An account that holds HR Manager and nothing else, the role that runs a payroll entry."""
	return _account_with("HR Manager")


def _account_with(role):
	"""An account that holds this role and nothing else."""
	email = f"swiss-payroll-{frappe.scrub(role)}@yopmail.com"
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": f"Swiss payroll {role}",
				"send_welcome_email": 0,
				"roles": [{"role": role}],
			}
		).insert(ignore_permissions=True)
	return email


SLIP_COMPONENTS = {
	"AVS Employer": {"is_employer_contribution": 1},
	"Vacation Pay Credited": {"ch_bases_only": 1},
	"Company Car": {},
}


class TestEmployerContributionsOfAPayrollEntry(unittest.TestCase):
	"""Which rows stay out of the net, and how an employer contribution is spread over the cost centers."""

	def setUp(self):
		cached_doc, cached_value = frappe.get_cached_doc, frappe.get_cached_value

		def doc(doctype, *args, **kwargs):
			if doctype == "Salary Component":
				return SLIP_COMPONENTS[args[0]]
			return cached_doc(doctype, *args, **kwargs)

		def value(doctype, name, field, *args, **kwargs):
			if doctype == "Salary Component":
				return SLIP_COMPONENTS[name].get(field)
			return cached_value(doctype, name, field, *args, **kwargs)

		for target, double in (("get_cached_doc", doc), ("get_cached_value", value)):
			patcher = patch.object(frappe, target, double)
			patcher.start()
			self.addCleanup(patcher.stop)

	def test_which_rows_stay_out_of_the_net(self):
		row = lambda component, left_out: {"salary_component": component, "do_not_include_in_total": left_out}  # noqa: E731
		self.assertTrue(outside_the_net(row("AVS Employer", 1)))
		self.assertTrue(outside_the_net(row("Vacation Pay Credited", 1)))
		# In the total, the slip took it off the net itself; upstream's own rows keep upstream's booking.
		self.assertFalse(outside_the_net(row("AVS Employer", 0)))
		self.assertFalse(outside_the_net(row("Company Car", 1)))

	def _entries(self, amounts, shares, accounts=("5700", "2271"), method=BOOKING_LIABILITY):
		rows = [
			{
				"salary_component": "AVS Employer",
				"do_not_include_in_total": 1,
				"amount": amount,
				"employee": f"E{n}",
				"salary_structure": "S",
			}
			for n, amount in enumerate(amounts)
		]
		rows.append({**rows[0], "salary_component": "Vacation Pay Credited"})
		entry = frappe._dict(
			company="C", get_payroll_cost_centers_for_employee=lambda employee, structure: shares
		)
		module = "hrms.regional.switzerland.accounting"
		with (
			patch(f"{module}._employer_contribution_accounts", return_value=accounts),
			patch(f"{module}.booking_method", return_value=method),
		):
			return employer_contribution_entries(entry, rows)

	def test_both_sides_hold_the_same_total_whatever_the_rounding(self):
		charges, liabilities = self._entries([100.01, 33.35], {"A": 33.33, "B": 33.33, "C": 33.34})
		self.assertEqual(flt(sum(charges.values()), 2), 133.36)
		self.assertEqual(
			{center: flt(amount, 2) for (account, center), amount in charges.items() if account == "5700"},
			{
				center: flt(amount, 2)
				for (account, center), amount in liabilities.items()
				if account == "2271"
			},
		)
		self.assertEqual(flt(charges[("5700", "A")], 2), 44.45)

	def test_a_contribution_of_zero_leaves_no_line(self):
		"""A journal entry refuses a line whose debit and credit are both zero, and the whole run with it."""
		self.assertEqual(self._entries([0.0], {"A": 100}), ({}, {}))

	def test_nothing_is_booked_under_the_social_charges_method(self):
		self.assertEqual(self._entries([100], {"A": 100}, method=BOOKING_CHARGES), ({}, {}))

	def test_a_missing_account_is_said(self):
		with self.assertRaisesRegex(frappe.ValidationError, "AVS Employer"):
			self._entries([100], {"A": 100}, accounts=(None, "2271"))


class TestBookingAndPayment(FrappeTestCase):
	"""Book a period, pay it, cancel — through the database, on a company of the site."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from hrms.regional.switzerland.test_payroll_hooks import (
			MONTHLY_COMPONENT,
			SwissPayrollHookCase,
			_ensure_component,
			_ensure_custom_fields,
			_ensure_wage_type,
		)

		_ensure_custom_fields()
		cls.MONTHLY = MONTHLY_COMPONENT
		cls.company = frappe.db.get_value("Company", {"country": "Switzerland"}, "name")
		if not cls.company:
			cls.company = frappe.db.get_value("Company", {}, "name")
			frappe.db.set_value("Company", cls.company, "country", "Switzerland")
		cls.employee = SwissPayrollHookCase._make_employee.__func__(cls)
		_ensure_component(
			MONTHLY_COMPONENT, "Earning", wage_type=_ensure_wage_type("1000", "Salaire mensuel")
		)
		_ensure_component("AVS/AI/APG Employee", "Deduction")
		_ensure_component("AVS/AI/APG Employer", "Deduction")
		frappe.db.set_value(
			"Salary Component",
			"AVS/AI/APG Employer",
			{"is_employer_contribution": 1, "do_not_include_in_total": 1},
		)

		# Accounts the company already has — creating some would depend on the site's schema.
		taken = []
		cls.acc = {
			"salaries": cls._account("Expense", "", taken),
			"charge": cls._account("Expense", "", taken),
			"avs": cls._account("Liability", "", taken),
			"payable": cls._account("Asset", "", taken),
			"bank": cls._account("Asset", ("Bank", "Cash"), taken),
		}
		cls._map(MONTHLY_COMPONENT, cls.acc["salaries"])
		cls._map("AVS/AI/APG Employee", cls.acc["avs"])
		cls._map("AVS/AI/APG Employer", cls.acc["avs"], cls.acc["charge"])
		cls.previous_payable = frappe.db.get_value("Company", cls.company, "default_payroll_payable_account")
		frappe.db.set_value("Company", cls.company, "default_payroll_payable_account", cls.acc["payable"])

	@classmethod
	def _account(cls, root_type, account_types, taken):
		"""A leaf account of the company of this root type and account type, not taken yet."""
		if isinstance(account_types, str):
			account_types = (account_types,)
		for row in frappe.get_all(
			"Account",
			filters={"company": cls.company, "is_group": 0, "disabled": 0, "root_type": root_type},
			fields=["name", "account_type"],
			order_by="name",
		):
			if (row.account_type or "") in account_types and row.name not in taken:
				taken.append(row.name)
				return row.name
		raise unittest.SkipTest(f"{cls.company} has no free {root_type} account of type {account_types}")

	@classmethod
	def _map(cls, component, account, expense=None):
		comp = frappe.get_doc("Salary Component", component)
		comp.set("accounts", [a for a in comp.accounts if a.company != cls.company])
		comp.append("accounts", {"company": cls.company, "account": account, "ch_expense_account": expense})
		comp.save(ignore_permissions=True)

	@classmethod
	def tearDownClass(cls):
		frappe.db.set_value("Company", cls.company, "default_payroll_payable_account", cls.previous_payable)
		super().tearDownClass()

	def setUp(self):
		# A period no other test and no site data uses: the booking takes every slip of it.
		year = 2031
		self.year, self.month = year, 2
		last = calendar.monthrange(year, 2)[1]
		self.start, self.end = date(year, 2, 1), date(year, 2, last)
		self._open_the_year(year)
		self.slip = f"_T-Swiss-Booking-{year}-02"
		self._insert_slip(self.slip, self.employee)

	def _insert_slip(self, name, employee, **values):
		frappe.db.delete("Salary Detail", {"parent": name})
		frappe.db.delete("Salary Slip", {"name": name})
		doc = frappe.get_doc(
			{
				"doctype": "Salary Slip",
				"employee": employee,
				"company": self.company,
				"currency": "CHF",
				"exchange_rate": 1,
				"payroll_frequency": "Monthly",
				"start_date": self.start,
				"end_date": self.end,
				"posting_date": self.end,
				"docstatus": 1,
				"gross_pay": 6000,
				"total_deduction": 318,
				"net_pay": 5682,
				"status": "Submitted",
				**values,
			}
		)
		doc.name = name
		doc.db_insert()
		for idx, (field, component, amount, dnit) in enumerate(
			(
				("earnings", self.MONTHLY, 6000, 0),
				("deductions", "AVS/AI/APG Employee", 318, 0),
				("deductions", "AVS/AI/APG Employer", 318, 1),
			),
			1,
		):
			row = frappe.get_doc(
				{
					"doctype": "Salary Detail",
					"parent": name,
					"parenttype": "Salary Slip",
					"parentfield": field,
					"idx": idx,
					"salary_component": component,
					"amount": amount,
					"default_amount": amount,
					"do_not_include_in_total": dnit,
				}
			)
			row.name = f"{name}-{idx}"
			row.db_insert()

	def _open_the_year(self, year):
		"""A copy of a real site has no fiscal year that far ahead: this company gets one, taken back with the test."""
		if get_fiscal_year(self.start, company=self.company, boolean=True):
			return
		self.addCleanup(frappe.cache().delete_value, "fiscal_years")
		frappe.get_doc(
			{
				"doctype": "Fiscal Year",
				"year": f"_T-Swiss-{year}",
				"year_start_date": date(year, 1, 1),
				"year_end_date": date(year, 12, 31),
				"companies": [{"company": self.company}],
			}
		).insert(ignore_permissions=True)
		frappe.cache().delete_value("fiscal_years")

	def _lines(self, entry):
		return {
			a.account: (flt(a.debit_in_account_currency, 2), flt(a.credit_in_account_currency, 2))
			for a in frappe.get_doc("Journal Entry", entry).accounts
		}

	def test_book_then_pay_then_cancel(self):
		from hrms.regional.switzerland.accounting import (
			cancel_salary_payment,
			post_payroll_accrual,
			post_salary_payment,
			salary_payment_entries,
		)

		booked = post_payroll_accrual(self.company, self.year, self.month)
		lines = self._lines(booked["journal_entry"])
		self.assertEqual(lines[self.acc["salaries"]], (6000.0, 0.0))
		self.assertEqual(lines[self.acc["charge"]], (318.0, 0.0))
		self.assertEqual(lines[self.acc["avs"]], (0.0, 636.0))  # employee + employer parts owed
		self.assertEqual(lines[self.acc["payable"]], (0.0, 5682.0))
		self.assertEqual(
			frappe.db.get_value("Salary Slip", self.slip, "ch_accrual_entry"), booked["journal_entry"]
		)

		with self.assertRaises(frappe.ValidationError):  # nothing left to book twice
			post_payroll_accrual(self.company, self.year, self.month)

		paid = post_salary_payment([self.slip], self.acc["bank"], self.end, "TEST-PROPOSAL")
		self.assertEqual(self._lines(paid)[self.acc["payable"]], (5682.0, 0.0))
		self.assertEqual(self._lines(paid)[self.acc["bank"]], (0.0, 5682.0))
		self.assertIsNone(post_salary_payment([self.slip], self.acc["bank"], self.end))  # paid once only

		# What a proposal lists before offering to cancel its payment.
		entries = salary_payment_entries([self.slip])
		self.assertEqual(
			[(e.name, e.cheque_no, flt(e.total_debit, 2)) for e in entries], [(paid, "TEST-PROPOSAL", 5682.0)]
		)

		# A booked slip is corrected through its entries, not cancelled on its own.
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc("Salary Slip", self.slip).cancel()

		self.assertEqual(cancel_salary_payment([self.slip]), 1)
		self.assertFalse(frappe.db.get_value("Salary Slip", self.slip, "ch_payment_entry"))
		self.assertEqual(salary_payment_entries([self.slip]), [])  # nothing left to cancel
		frappe.get_doc("Journal Entry", booked["journal_entry"]).cancel()
		self.assertFalse(frappe.db.get_value("Salary Slip", self.slip, "ch_accrual_entry"))

	def test_salaries_booked_by_a_payroll_entry_are_not_booked_twice(self):
		"""Slips submitted from a Payroll Entry come with HRMS's own salary entry."""
		from hrms.regional.switzerland.accounting import payroll_entry_bookings, post_payroll_accrual

		payroll_entry, entry = "_T-Swiss-PE-2031-02", "_T-Swiss-PE-JV-2031-02"
		frappe.db.set_value("Salary Slip", self.slip, "payroll_entry", payroll_entry, update_modified=False)
		je = frappe.get_doc(
			{
				"doctype": "Journal Entry",
				"company": self.company,
				"posting_date": self.end,
				"voucher_type": "Journal Entry",
				"docstatus": 1,
			}
		)
		je.name = entry
		je.db_insert()
		line = frappe.get_doc(
			{
				"doctype": "Journal Entry Account",
				"parent": entry,
				"parenttype": "Journal Entry",
				"parentfield": "accounts",
				"idx": 1,
				"account": self.acc["payable"],
				"credit_in_account_currency": 5682,
				"reference_type": "Payroll Entry",
				"reference_name": payroll_entry,
			}
		)
		line.name = f"{entry}-1"
		line.db_insert()
		try:
			self.assertEqual(payroll_entry_bookings([payroll_entry, None]), {payroll_entry: entry})
			with self.assertRaises(frappe.ValidationError):
				post_payroll_accrual(self.company, self.year, self.month)
			self.assertFalse(frappe.db.get_value("Salary Slip", self.slip, "ch_accrual_entry"))

			# HRMS's entry cancelled: nothing stands in the way of the Swiss booking any more.
			frappe.db.set_value("Journal Entry", entry, "docstatus", 2, update_modified=False)
			self.assertEqual(payroll_entry_bookings([payroll_entry]), {})
		finally:
			frappe.db.delete("Journal Entry Account", {"parent": entry})
			frappe.db.delete("Journal Entry", {"name": entry})

	def _payroll_entry(self):
		"""The slip of setUp as a Payroll Entry made it, with the vacation pay a slip carries for its bases only."""
		from hrms.regional.switzerland.test_payroll_hooks import _ensure_component

		_ensure_component("Vacation Pay Credited", "Earning")
		frappe.db.set_value(
			"Salary Component", "Vacation Pay Credited", {"ch_bases_only": 1, "do_not_include_in_total": 1}
		)
		self._map("Vacation Pay Credited", self.acc["salaries"])
		for component in ("AVS/AI/APG Employer", "Vacation Pay Credited"):
			frappe.clear_document_cache("Salary Component", component)
		row = frappe.get_doc(
			{
				"doctype": "Salary Detail",
				"parent": self.slip,
				"parenttype": "Salary Slip",
				"parentfield": "earnings",
				"idx": 4,
				"salary_component": "Vacation Pay Credited",
				"amount": 480,
				"default_amount": 480,
				"do_not_include_in_total": 1,
			}
		)
		row.name = f"{self.slip}-4"
		row.db_insert()

		doc = frappe.get_doc(
			{
				"doctype": "Payroll Entry",
				"company": self.company,
				"posting_date": self.end,
				"currency": "CHF",
				"exchange_rate": 1,
				"payroll_frequency": "Monthly",
				"start_date": self.start,
				"end_date": self.end,
				"cost_center": frappe.get_cached_value("Company", self.company, "cost_center"),
				"payroll_payable_account": self.acc["payable"],
				"payment_account": self.acc["bank"],
				"docstatus": 1,
			}
		)
		doc.name = f"_T-Swiss-Payroll-Run-{self.year}-02"
		doc.db_insert()
		self.addCleanup(frappe.db.delete, "Payroll Entry", {"name": doc.name})
		frappe.db.set_value(
			"Salary Slip",
			self.slip,
			{"payroll_entry": doc.name, "status": "Submitted"},
			update_modified=False,
		)
		return frappe.get_doc("Payroll Entry", doc.name)

	def _booked_and_paid(self, payroll_entry):
		"""What HR does: the slips of the entry are booked, then its bank entry is made."""
		slip = frappe.get_doc("Salary Slip", self.slip)
		with as_role(_hr_manager()):
			payroll_entry.make_accrual_jv_entry([slip])
			paid = payroll_entry.make_bank_entry()
		return self._lines(frappe.db.get_value("Salary Slip", self.slip, "journal_entry")), self._lines(
			paid.name
		)

	@change_settings("Payroll Settings", {"process_payroll_accounting_entry_based_on_employee": 0})
	def test_a_payroll_entry_owes_and_pays_the_net_of_its_slips(self):
		"""neoffice-maintenance#4313: the bank entry of a run was short by the employer contributions, like the net
		payable before it, and their charge was booked nowhere."""
		booked, paid = self._booked_and_paid(self._payroll_entry())
		self.assertEqual(
			booked,
			{
				self.acc["salaries"]: (6000.0, 0.0),  # without the 480 of vacation pay, credited and not paid
				self.acc["charge"]: (318.0, 0.0),
				self.acc["avs"]: (0.0, 636.0),  # employee + employer parts owed
				self.acc["payable"]: (0.0, 5682.0),
			},
		)
		self.assertEqual(paid, {self.acc["payable"]: (5682.0, 0.0), self.acc["bank"]: (0.0, 5682.0)})

	@change_settings("Payroll Settings", {"process_payroll_accounting_entry_based_on_employee": 1})
	def test_a_payroll_entry_booked_by_employee_owes_and_pays_the_net_too(self):
		booked, paid = self._booked_and_paid(self._payroll_entry())
		self.assertEqual(booked[self.acc["charge"]], (318.0, 0.0))
		self.assertEqual(booked[self.acc["payable"]], (0.0, 5682.0))
		self.assertEqual(paid, {self.acc["payable"]: (5682.0, 0.0), self.acc["bank"]: (0.0, 5682.0)})

	@change_settings("Payroll Settings", {"process_payroll_accounting_entry_based_on_employee": 0})
	def test_a_run_without_employer_contribution_is_booked_as_upstream_does(self):
		payroll_entry = self._payroll_entry()
		frappe.db.delete("Salary Detail", {"parent": self.slip, "do_not_include_in_total": 1})
		booked, paid = self._booked_and_paid(payroll_entry)
		self.assertEqual(
			booked,
			{
				self.acc["salaries"]: (6000.0, 0.0),
				self.acc["avs"]: (0.0, 318.0),
				self.acc["payable"]: (0.0, 5682.0),
			},
		)
		self.assertEqual(paid, {self.acc["payable"]: (5682.0, 0.0), self.acc["bank"]: (0.0, 5682.0)})

	@change_settings("Payroll Settings", {"process_payroll_accounting_entry_based_on_employee": 0})
	def test_a_withheld_salary_is_owed_then_paid_apart_and_whole(self):
		payroll_entry = self._payroll_entry()
		cycle = frappe.get_doc(
			{
				"doctype": "Salary Withholding Cycle",
				"parent": "_T-Swiss-Withholding",
				"parenttype": "Salary Withholding",
				"parentfield": "cycles",
				"from_date": self.start,
				"to_date": self.end,
				"docstatus": 1,
			}
		)
		cycle.name = f"_T-Swiss-Withholding-{self.year}-02"
		cycle.db_insert()
		self.addCleanup(frappe.db.delete, "Salary Withholding Cycle", {"name": cycle.name})
		frappe.db.set_value(
			"Salary Slip", self.slip, {"status": "Withheld", "salary_withholding_cycle": cycle.name}
		)

		slip = frappe.get_doc("Salary Slip", self.slip)
		with as_role(_hr_manager()):
			payroll_entry.make_accrual_jv_entry([slip])
			self.assertIsNone(payroll_entry.make_bank_entry())  # the only salary of the run is held back
			released = payroll_entry.make_bank_entry(for_withheld_salaries=True)
		booked = self._lines(frappe.db.get_value("Salary Slip", self.slip, "journal_entry"))
		self.assertEqual(booked[self.acc["payable"]], (0.0, 5682.0))
		self.assertEqual(
			self._lines(released.name),
			{self.acc["payable"]: (5682.0, 0.0), self.acc["bank"]: (0.0, 5682.0)},
		)
		self.assertEqual(
			frappe.db.get_value("Salary Withholding Cycle", cycle.name, "journal_entry"), released.name
		)

	@change_settings("Payroll Settings", {"process_payroll_accounting_entry_based_on_employee": 0})
	def test_the_payment_file_transfers_what_the_bank_entry_books(self):
		"""The pain.001 reads the net pay of the slips; the bank entry adds their rows up: the same amount."""
		from hrms.regional.switzerland.payment_file import get_salary_payments

		frappe.db.set_value("Employee", self.employee, "bank_ac_no", "CH93 0076 2011 6238 5295 7")
		_booked, paid = self._booked_and_paid(self._payroll_entry())
		with as_role(_hr_manager()):
			payments = get_salary_payments(self.company, self.year, self.month)["payments"]
		self.assertEqual([(p["salary_slip"], p["amount"]) for p in payments], [(self.slip, 5682.0)])
		self.assertEqual(paid[self.acc["bank"]], (0.0, 5682.0))

	@change_settings("Payroll Settings", {"process_payroll_accounting_entry_based_on_employee": 0})
	def test_a_payroll_entry_books_no_employer_charge_under_the_social_charges_method(self):
		before = frappe.db.get_value("Company", self.company, "ch_payroll_booking_method")
		self.addCleanup(
			frappe.db.set_value,
			"Company",
			self.company,
			"ch_payroll_booking_method",
			before or BOOKING_LIABILITY,
		)
		frappe.db.set_value("Company", self.company, "ch_payroll_booking_method", BOOKING_CHARGES)
		booked, paid = self._booked_and_paid(self._payroll_entry())
		self.assertNotIn(self.acc["charge"], booked)
		self.assertEqual(booked[self.acc["avs"]], (0.0, 318.0))
		self.assertEqual(booked[self.acc["payable"]], (0.0, 5682.0))
		self.assertEqual(paid[self.acc["bank"]], (0.0, 5682.0))

	def _withheld_colleague(self):
		"""A second employee whose salary of the month HR holds back, and the first one's, paid as usual."""
		email = "swiss-payroll-withheld@yopmail.com"
		colleague = frappe.db.get_value("Employee", {"personal_email": email}, "name")
		if not colleague:
			doc = frappe.copy_doc(frappe.get_doc("Employee", self.employee))
			doc.update({"last_name": "Withheld", "personal_email": email})
			colleague = doc.insert(ignore_permissions=True).name
		for employee, name, iban in (
			(self.employee, "Zz Paid", "CH93 0076 2011 6238 5295 7"),
			(colleague, "Zz Withheld", "CH56 0483 5012 3456 7800 9"),
		):
			frappe.db.set_value(
				"Employee",
				employee,
				{
					"employee_name": name,
					"bank_ac_no": iban,
					"permanent_address": "Rue du Test 1\n1000 Lausanne",
				},
			)
		withholding = frappe.get_doc(
			{
				"doctype": "Salary Withholding",
				"employee": colleague,
				"employee_name": "Zz Withheld",
				"company": self.company,
				"posting_date": self.start,
				"payroll_frequency": "Monthly",
				"number_of_withholding_cycles": 1,
				"from_date": self.start,
				"to_date": self.end,
				"cycles": [{"from_date": self.start, "to_date": self.end}],
			}
		)
		with as_role(_hr_manager()):
			withholding.insert()
			withholding.submit()
		self.assertEqual(withholding.status, "Withheld")
		held = f"_T-Swiss-Withheld-{self.year}-02"
		self.addCleanup(self._forget_the_colleague, held, withholding.name)
		self._insert_slip(
			held,
			colleague,
			employee_name="Zz Withheld",
			status="Withheld",
			salary_withholding=withholding.name,
			salary_withholding_cycle=withholding.cycles[0].name,
		)
		frappe.db.set_value("Salary Slip", self.slip, "employee_name", "Zz Paid")
		return held, withholding.name

	def _forget_the_colleague(self, held, withholding):
		"""The tests of the class share their transaction: the next one starts without this salary and its payments."""
		if frappe.db.exists("DocType", "Payment Proposal"):
			for proposal in self._proposals_of(self.slip, held):
				frappe.db.delete("Payment Proposal Salary Slip", {"parent": proposal})
				frappe.db.delete("Payment Proposal", {"name": proposal})
		frappe.db.delete("Salary Withholding Cycle", {"parent": withholding})
		frappe.db.delete("Salary Withholding", {"name": withholding})
		frappe.db.delete("Salary Detail", {"parent": held})
		frappe.db.delete("Salary Slip", {"name": held})

	def _proposals_of(self, *slips):
		return frappe.get_all(
			"Payment Proposal Salary Slip",
			filters={"salary_slip": ["in", slips]},
			pluck="parent",
			distinct=True,
			order_by=None,
		)

	def _as_hr(self, method, *args):
		with as_role(_hr_manager()):
			return method(self.company, self.year, self.month, *args)

	def test_the_payment_file_leaves_a_withheld_salary_out_and_says_so(self):
		"""neoffice-maintenance#4314: the pain.001 transferred the salary HR had held back."""
		self._withheld_colleague()
		data = self._as_hr(payment_file.get_salary_payments)
		self.assertEqual([p["salary_slip"] for p in data["payments"]], [self.slip])
		self.assertEqual(data["total"], 5682.0)
		self.assertEqual(
			[(i["employee"], i["level"]) for i in data["issues"] if "withheld" in i["message"]],
			[("Zz Withheld", "warning")],
		)

	def test_a_month_with_nothing_but_withheld_salaries_has_no_payment_file(self):
		self._withheld_colleague()
		frappe.db.set_value("Salary Slip", self.slip, "status", "Withheld")
		with self.assertRaisesRegex(frappe.ValidationError, "withheld"):
			self._as_hr(payment_file.generate_pain001)

	def test_the_cycle_counts_what_is_left_to_pay_without_the_withheld_salary(self):
		held, _withholding = self._withheld_colleague()
		state = self._as_hr(monthly_cycle.summary)
		self.assertEqual([w["slip"] for w in state["withheld"]], [held])
		totals = state["totals"]
		self.assertEqual((totals["submitted"], totals["net"]), (2, 11364.0))
		self.assertEqual((totals["to_pay"], totals["net_to_pay"]), (1, 5682.0))

	def test_a_released_salary_is_paid_like_any_other(self):
		held, withholding = self._withheld_colleague()
		self.assertEqual(self._as_hr(monthly_cycle.release_withheld_salaries, [held]), {"released": [held]})
		self.assertEqual(frappe.db.get_value("Salary Slip", held, "status"), "Submitted")
		self.assertEqual(frappe.db.get_value("Salary Withholding", withholding, "status"), "Released")
		payments = self._as_hr(payment_file.get_salary_payments)["payments"]
		self.assertEqual({p["salary_slip"] for p in payments}, {self.slip, held})
		self.assertEqual(self._as_hr(monthly_cycle.summary)["totals"]["to_pay"], 2)
		with self.assertRaises(frappe.ValidationError):  # once
			self._as_hr(monthly_cycle.release_withheld_salaries, [held])

	def test_only_who_may_withhold_a_salary_releases_it(self):
		held, _withholding = self._withheld_colleague()
		for role in ("HR User", "Accounts Manager"):
			with as_role(_account_with(role)), self.assertRaises(frappe.PermissionError):
				monthly_cycle.release_withheld_salaries(self.company, self.year, self.month, [held])
		self.assertEqual(frappe.db.get_value("Salary Slip", held, "status"), "Withheld")

	@change_settings("Payroll Settings", {"process_payroll_accounting_entry_based_on_employee": 0})
	def test_a_salary_booked_by_a_payroll_entry_is_released_by_its_bank_entry(self):
		"""Released here, the bank entry of its Payroll Entry would find nobody to pay any more."""
		payroll_entry = self._payroll_entry()
		slip = frappe.get_doc("Salary Slip", self.slip)
		with as_role(_hr_manager()):
			payroll_entry.make_accrual_jv_entry([slip])
		frappe.get_doc(
			"Journal Entry", frappe.db.get_value("Salary Slip", self.slip, "journal_entry")
		).db_set("docstatus", 1)
		frappe.db.set_value("Salary Slip", self.slip, "status", "Withheld")
		with self.assertRaisesRegex(frappe.ValidationError, payroll_entry.name):
			self._as_hr(monthly_cycle.release_withheld_salaries, [self.slip])
		self.assertEqual(
			[(w["slip"], w["payroll_entry"]) for w in self._as_hr(monthly_cycle.summary)["withheld"]],
			[(self.slip, payroll_entry.name)],
		)

	def test_the_proposal_leaves_a_withheld_salary_out_then_pays_it_alone_and_once(self):
		if not frappe.db.exists("DocType", "Payment Proposal"):
			self.skipTest("the payment proposals come with ERPNextSwiss")
		held, _withholding = self._withheld_colleague()
		self.assertTrue(post_payroll_accrual(self.company, self.year, self.month))
		first = self._as_hr(monthly_cycle.create_salary_payment_proposal)
		self.assertEqual((first["count"], first["total"], first["withheld"]), (1, 5682.0, ["Zz Withheld"]))
		self.assertEqual(self._proposed(first["proposal"]), [self.slip])
		self.assertEqual(self._as_hr(monthly_cycle.summary)["totals"]["to_pay"], 0)
		# Asked again while it is still withheld: the same proposal, nothing more.
		again = self._as_hr(monthly_cycle.create_salary_payment_proposal)
		self.assertEqual((again["proposal"], again["existing"]), (first["proposal"], True))

		self._as_hr(monthly_cycle.release_withheld_salaries, [held])
		self.assertEqual(self._as_hr(monthly_cycle.summary)["totals"]["net_to_pay"], 5682.0)
		self.assertEqual(
			[p["salary_slip"] for p in self._as_hr(payment_file.get_salary_payments)["payments"]], [held]
		)
		second = self._as_hr(monthly_cycle.create_salary_payment_proposal)
		self.assertNotEqual(second["proposal"], first["proposal"])
		self.assertEqual(self._proposed(second["proposal"]), [held])
		self.assertEqual(self._as_hr(monthly_cycle.create_salary_payment_proposal)["existing"], True)

	def test_a_month_of_withheld_salaries_makes_no_proposal(self):
		if not frappe.db.exists("DocType", "Payment Proposal"):
			self.skipTest("the payment proposals come with ERPNextSwiss")
		self._withheld_colleague()
		post_payroll_accrual(self.company, self.year, self.month)
		frappe.db.set_value("Salary Slip", self.slip, "status", "Withheld")
		result = self._as_hr(monthly_cycle.create_salary_payment_proposal)
		self.assertEqual((result["proposal"], result["withheld"]), (None, ["Zz Paid", "Zz Withheld"]))

	def _proposed(self, proposal):
		return frappe.get_all(
			"Payment Proposal Salary Slip", filters={"parent": proposal}, pluck="salary_slip"
		)

	def test_a_payment_before_the_booking_is_refused(self):
		from hrms.regional.switzerland.accounting import post_salary_payment

		with self.assertRaises(frappe.ValidationError):
			post_salary_payment([self.slip], self.acc["bank"], self.end)
