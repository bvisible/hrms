# //// Neoffice — added file (no upstream equivalent): the company payroll setup wizard and the
# //// default social insurance configuration it relies on.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import datetime
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from hrms.regional.switzerland.company_setup import (
	COMPANY_FIELDS,
	apply_company_setup,
	get_company_setup,
)
from hrms.regional.switzerland.employee_wizard import create_employee
from hrms.regional.switzerland.setup import get_swiss_salary_component_definitions

# CI's test company. Anywhere else the tests run on the site's own Swiss company: since 2026-09-26
# they run on a clone of a real site, where a company created empty would prove nothing (#826).
CI_COMPANY = "_Test Company 1"
CONFIG_TABLES = ("Swiss Extra Salary", "Swiss Lohnausweis Mapping", "Swiss Insurance Solution")


def site_company():
	"""CI's test company when the site has it, else the site's own Swiss company, the default first."""
	if frappe.db.exists("Company", CI_COMPANY):
		return CI_COMPANY
	default = frappe.defaults.get_global_default("company")
	if default and frappe.db.get_value("Company", default, "country") == "Switzerland":
		return default
	return frappe.db.get_value("Company", {"country": "Switzerland"}, "name", order_by="creation asc")


def footprint(company):
	"""What these tests write on a site, read back to prove they leave it as they found it."""
	state = {"leave_types": frappe.get_all("Leave Type", fields=["name", "modified"], order_by="name")}
	if company:
		state.update(
			company=frappe.db.get_value("Company", company, "modified"),
			configs=frappe.get_all(
				"Swiss Social Insurance Config",
				filters={"company": company},
				fields=["name", "modified"],
				order_by="name",
			),
			employees=frappe.db.count("Employee", {"company": company}),
			structures=frappe.db.count("Salary Structure", {"company": company}),
		)
	return state


class SiteSafeTestCase(FrappeTestCase):
	"""Safe on a clone of a real site (#826). The endpoints under test commit, and Frappe does not
	stop a test from committing: commits are disarmed, every test is rolled back, and at the end the
	class checks that the company's setup, its employees and the leave types are exactly as it found
	them."""

	needs_company = True

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = site_company()
		cls.addClassCleanup(cls.check_left_as_found, footprint(cls.company))

	@classmethod
	def check_left_as_found(cls, before):
		frappe.db.rollback()
		after = footprint(cls.company)
		if after != before:
			changed = ", ".join(key for key in before if after.get(key) != before[key])
			raise AssertionError(f"{cls.__name__} changed the site: {changed}")

	def setUp(self):
		frappe.set_user("Administrator")
		if self.needs_company and not self.company:
			self.skipTest("no Swiss company on this site")
		# With commits disarmed nothing resets Frappe's count of the transaction's writes, so its own
		# guard (check_implicit_commit) refuses what MariaDB would commit implicitly — a schema change,
		# a new transaction — once the test has written (proved on prodclone.local, 2026-09-26).
		disarmed = patch.object(frappe.db, "commit", lambda *args, **kwargs: None)
		disarmed.start()
		self.addCleanup(disarmed.stop)

	def tearDown(self):
		frappe.db.rollback()


class TestCompanyPayrollSetup(SiteSafeTestCase):
	def setUp(self):
		super().setUp()
		# The company as the wizard first meets it: no Swiss configuration, no answer yet. On a real
		# site's company this clears its own setup, inside the test only: rolled back in tearDown.
		configs = frappe.get_all(
			"Swiss Social Insurance Config", filters={"company": self.company}, pluck="name"
		)
		if configs:
			for table in CONFIG_TABLES:
				frappe.db.delete(
					table, {"parenttype": "Swiss Social Insurance Config", "parent": ("in", configs)}
				)
			frappe.db.delete("Swiss Social Insurance Config", {"name": ("in", configs)})
		frappe.db.set_value(
			"Company",
			self.company,
			dict.fromkeys((*COMPANY_FIELDS, "ch_default_social_insurance_config")),
			update_modified=False,
		)

	def config(self, canton, **values):
		return frappe.get_doc(
			{"doctype": "Swiss Social Insurance Config", "company": self.company, "canton": canton, **values}
		).insert()

	def test_the_first_configuration_is_the_default(self):
		self.assertEqual(self.config("VD").is_default, 1)
		self.assertEqual(self.config("GE").is_default, 0)

	def test_one_default_per_company(self):
		first = self.config("VD")
		second = self.config("GE", is_default=1)
		self.assertEqual(second.is_default, 1)
		self.assertEqual(frappe.db.get_value("Swiss Social Insurance Config", first.name, "is_default"), 0)

	def test_the_form_shows_the_legal_limits_of_the_year(self):
		"""The limits of an older year give way to the ones of this year; the company's own amount stays."""
		from hrms.patches.v15_0.switzerland_lpp_limits_of_the_year import execute
		from hrms.regional.switzerland.constants import get_yearly_constants

		config = self.config(
			"VD",
			lpp_entry_threshold=22_680,
			lpp_coordination_deduction=13_230,
			lpp_minimum_insured_salary=3_780,
		)
		with patch("hrms.patches.v15_0.switzerland_lpp_limits_of_the_year.getdate") as today:
			today.return_value = datetime.date(2027, 1, 4)
			execute()
		config.reload()
		of_2027 = get_yearly_constants(2027)
		self.assertEqual(config.lpp_entry_threshold, of_2027["lpp_entry_threshold"])
		self.assertEqual(config.lpp_minimum_insured_salary, of_2027["lpp_minimum_insured_salary"])
		self.assertEqual(config.lpp_coordination_deduction, 13_230)

	def test_the_wizard_proposes_the_defaults(self):
		values = get_company_setup(self.company)
		self.assertEqual(values.ch_payroll_booking_method, "Social Insurance Liability")
		self.assertEqual(values.ch_third_party_allowance_booking, "Salaries")
		self.assertEqual(values.lpp_employer_share_pct, 50)
		self.assertIsNone(values.config)

	def test_the_wizard_writes_the_company_and_its_default_configuration(self):
		result = apply_company_setup(
			{
				"company": self.company,
				"canton": "NE",
				"ch_contact_person": "Payroll Office",
				"ch_contact_phone": "+41 32 000 00 00",
				"ch_payroll_booking_method": "Social Charges",
				"ch_third_party_allowance_booking": "Salaries",
				"avs_admin_fee_rate": 1.2,
				"laa_nonprofessional_rate": 1.1,
				"lpp_employer_share_pct": 60,
				"thirteenth_month_mode": "Annual",
				"qst_enabled": 1,
				"lohnausweis_expense_regulation_canton": "NE",
				"lohnausweis_expense_regulation_date": "2024-05-01",
				"configure_accounts": 0,
			}
		)
		config = frappe.get_doc("Swiss Social Insurance Config", result["config"])
		self.assertEqual((config.canton, config.is_default), ("NE", 1))
		self.assertEqual((config.avs_admin_fee_rate, config.lpp_employer_share_pct), (1.2, 60))
		self.assertEqual(config.lohnausweis_expense_regulation_canton, "NE")
		company = frappe.db.get_value(
			"Company",
			self.company,
			["ch_payroll_booking_method", "ch_contact_person", "ch_default_social_insurance_config"],
			as_dict=True,
		)
		self.assertEqual(company.ch_payroll_booking_method, "Social Charges")
		self.assertEqual(company.ch_contact_person, "Payroll Office")
		self.assertEqual(company.ch_default_social_insurance_config, config.name)

	def test_a_new_canton_starts_from_the_current_default(self):
		self.config("VD", avs_admin_fee_rate=0.8, family_allowance_rate=2.45)
		result = apply_company_setup({"company": self.company, "canton": "FR", "configure_accounts": 0})
		new = frappe.get_doc("Swiss Social Insurance Config", result["config"])
		self.assertEqual((new.canton, new.is_default), ("FR", 1))
		self.assertEqual((new.avs_admin_fee_rate, new.family_allowance_rate), (0.8, 2.45))

	def test_an_account_of_another_company_is_refused(self):
		other = frappe.db.get_value("Account", {"company": ("!=", self.company), "is_group": 0}, "name")
		if not other:
			self.skipTest("no account of another company")
		with self.assertRaises(frappe.ValidationError):
			apply_company_setup(
				{"company": self.company, "canton": "VD", "default_payroll_payable_account": other}
			)

	# //// Neoffice — added (29.12.2026): a list in the place of the company was read as a condition of the query.
	def test_a_condition_in_the_place_of_the_company_is_no_company(self):
		with self.assertRaises((frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError)):
			apply_company_setup({"company": ["like", "%"], "canton": "VD", "configure_accounts": 0})

	# //// Neoffice — added (2026-09-24): each company gets its own Swiss structure, submitted.
	def test_the_wizard_gives_the_company_its_own_salary_structure(self):
		for name, abbr in (("AVS/AI/APG Employee", "AVS_EE"), ("AC/ALV Employee", "AC_EE")):
			if not frappe.db.exists("Salary Component", name):
				frappe.get_doc(
					{
						"doctype": "Salary Component",
						"salary_component": name,
						"salary_component_abbr": abbr,
						"type": "Deduction",
					}
				).insert()
		# Creating the monthly salary component from the catalogue commits: disarmed (SiteSafeTestCase).
		name = apply_company_setup({"company": self.company, "canton": "VD", "configure_accounts": 0})[
			"salary_structure"
		]
		structure = frappe.get_doc("Salary Structure", name)
		self.assertEqual(
			(structure.company, structure.docstatus, structure.is_active), (self.company, 1, "Yes")
		)
		self.assertIn("AVS/AI/APG Employee", [row.salary_component for row in structure.deductions])
		if frappe.db.exists("Swiss Wage Type", "CH-WT-1000"):
			earning = structure.earnings[0].salary_component
			self.assertEqual(frappe.db.get_value("Salary Component", earning, "ch_wage_type"), "CH-WT-1000")
		# Run again: the same structure, not a second one.
		again = apply_company_setup({"company": self.company, "canton": "VD", "configure_accounts": 0})
		self.assertEqual(again["salary_structure"], name)

	# //// Neoffice — added (29.12.2026): a site made from a copy never played Frappe's setup wizard, which creates the Swiss
	# //// components: its structure had no deduction, its first salary slip was refused, and the monthly salary had no account.
	def test_a_site_without_the_swiss_components_gets_a_structure_with_its_deductions_and_accounts(self):
		from hrms.regional.switzerland.accounting import _company_accounts, pick_account

		structures = frappe.get_all("Salary Structure", {"company": self.company}, pluck="name")
		components = {row["name"] for row in get_swiss_salary_component_definitions()}
		components |= set(frappe.get_all("Salary Component", {"ch_wage_type": ("is", "set")}, pluck="name"))
		# Rolled back with the test.
		for doctype, names in (("Salary Structure", structures), ("Salary Component", list(components))):
			if names:
				frappe.db.delete(doctype, {"name": ("in", names)})
		for child, names in (("Salary Detail", structures), ("Salary Component Account", list(components))):
			if names:
				frappe.db.delete(child, {"parent": ("in", names)})

		frappe.clear_messages()
		result = apply_company_setup({"company": self.company, "canton": "VD", "configure_accounts": 1})
		# no warning about an account that the set-up assigns a moment later
		self.assertNotIn("AVS/AI/APG Employee", str(frappe.local.message_log))
		self.assertFalse(frappe.flags.mute_messages)
		structure = frappe.get_doc("Salary Structure", result["salary_structure"])
		deductions = [row.salary_component for row in structure.deductions]
		for name in ("AVS/AI/APG Employee", "AC/ALV Employee", "LAA Non-Professional Employee"):
			self.assertIn(name, deductions)
		if pick_account(_company_accounts(self.company), "salaries"):
			self.assertTrue(
				frappe.db.get_value(
					"Salary Component Account",
					{"parent": structure.earnings[0].salary_component, "company": self.company},
					"account",
				)
			)


class TestEmployeeWizardPaymentDetails(SiteSafeTestCase):
	"""The wizard records what paying the employee needs: the IBAN and the postal address."""

	IBAN = "CH93 0076 2011 6238 5295 7"

	def data(self, **values):
		return {
			"first_name": "Wizard",
			"last_name": "PaymentTest",
			"gender": frappe.db.get_value("Gender", {}, "name"),
			"date_of_birth": "1990-01-01",
			"company": self.company,
			"date_of_joining": "2026-01-01",
			"address_street": "Rue du Lac 15",
			"address_town": "1003 Lausanne",
			**values,
		}

	def test_address_and_iban_are_recorded(self):
		employee = create_employee(self.data(iban=self.IBAN))["employee"]
		values = frappe.db.get_value(
			"Employee", employee, ["permanent_address", "bank_ac_no", "salary_mode"], as_dict=True
		)
		self.assertEqual(values.permanent_address, "Rue du Lac 15\n1003 Lausanne")
		self.assertEqual((values.bank_ac_no, values.salary_mode), ("CH9300762011623852957", "Bank"))

	def test_a_wrong_iban_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			create_employee(self.data(iban="CH93 0076 2011 6238 5295 8"))

	# //// Neoffice — 2026-09-24: hired through the API without qst_subject, a B permit was created
	# //// not subject to source tax (found by the HR assistant's end-to-end test).
	def _subject(self, **values):
		# Several hires in one test: each its own name, since a site may name employees by their full
		# name (HR Settings), where a second "Wizard PaymentTest" is a duplicate (prodclone, #826).
		employee = create_employee(
			self.data(canton="ZH", last_name=frappe.generate_hash(length=8), **values)
		)["employee"]
		return frappe.db.get_value("Employee", employee, "ch_qst_subject")

	def test_the_permit_decides_the_source_tax_when_the_caller_does_not(self):
		self.assertEqual(self._subject(permit_type="Permit B (Residence)"), 1)
		self.assertEqual(self._subject(permit_type="Permit C (Settlement)"), 0)

	def test_an_explicit_choice_is_kept(self):
		"""Ordinary taxation of a B permit married to a Swiss: the caller says so."""
		self.assertEqual(self._subject(permit_type="Permit B (Residence)", qst_subject=0), 0)


class TestEmployeeWizardHiring(SiteSafeTestCase):
	"""« C'est très compliqué de créer un employé » (24.09): the wizard asks the situation, not the
	tariff letter, and records what the payroll needs afterwards — e-mail for the payslips, the
	vacation of the year, the canton the source tax goes to."""

	def setUp(self):
		super().setUp()
		from hrms.regional.switzerland.setup import vacation_leave_type

		# The site's vacation type (by its mark, whatever it is called: #2793): a test site may have no leave type at all.
		if not vacation_leave_type():
			frappe.get_doc({"doctype": "Leave Type", "leave_type_name": "Privilege Leave"}).insert()

	def test_the_boot_says_whether_the_swiss_payroll_runs(self):
		# The whole fleet is Swiss: only a site with a payroll configuration hires through the wizard.
		from hrms.regional.switzerland import employee_wizard

		for configs, expected in ((2, True), (0, False)):
			bootinfo = frappe._dict()
			with patch.object(employee_wizard.frappe.db, "count", return_value=configs):
				employee_wizard.extend_bootinfo(bootinfo)
			self.assertIs(bootinfo.swiss_payroll, expected)

	def test_only_hr_staff_reaches_the_hiring_endpoints(self):
		# A portal customer read the company's salary structures through wizard_defaults: the
		# company check reads User Permission restrictions, not roles (three-identity test, 24.09).
		from hrms.regional.switzerland import employee_wizard

		with patch.object(employee_wizard.frappe, "has_permission", return_value=False):
			for call in (
				lambda: employee_wizard.wizard_defaults(self.company),
				lambda: employee_wizard.suggest_source_tax({"permit_type": "Permit B (Residence)"}),
				lambda: employee_wizard.create_employee({"first_name": "Nobody", "company": self.company}),
			):
				self.assertRaises(frappe.PermissionError, call)

	def test_a_church_member_in_valais_is_shown_the_tariff_the_payroll_uses(self):
		# Valais publishes no "...Y" code: the wizard announced missing tariffs for A0Y, the payroll
		# then taxed A0N (bench against the certified engine, 2026-09-26).
		from hrms.regional.switzerland import employee_wizard, source_tax

		def exists(canton, tariff_code, reference_date, tariff_type="SAL"):
			return (canton, tariff_code) == ("VS", "A0N")

		with (
			patch.object(source_tax, "tariff_code_exists", exists),
			patch.object(employee_wizard, "tariff_code_exists", exists),
		):
			res = employee_wizard.suggest_source_tax(
				{
					"permit_type": "Permit B (Residence)",
					"residence_canton": "VS",
					"marital_status": "Single",
					"church_tax": 1,
				}
			)
		self.assertEqual((res["tariff_code"], res["tariff_available"]), ("A0N", True))
		self.assertTrue(any(note.endswith("A0N.") for note in res["notes"]), res["notes"])

	def test_the_cross_border_note_names_the_letter_of_the_situation(self):
		# A married German commuter with one income is on M: the note said L, the first letter of
		# the German family, next to a tariff M2N (screen test, 24.09).
		from hrms.regional.switzerland.employee_wizard import suggest_source_tax

		res = suggest_source_tax(
			{
				"permit_type": "Permit G (Cross-border)",
				"is_cross_border": 1,
				"residence_country": "DE",
				"de_gre1": 1,
				"marital_status": "Married",
				"num_children": 2,
				"canton": "VD",
			}
		)
		self.assertEqual(res["suggested_letter"], "M")
		self.assertTrue(res["tariff_code"].startswith("M2"))
		self.assertTrue(any(note.endswith(" M.") for note in res["notes"]), res["notes"])
		self.assertFalse(any(note.endswith(" L.") for note in res["notes"]), res["notes"])

	def test_the_letter_follows_the_personal_situation(self):
		from hrms.regional.switzerland.employee_wizard import tariff_letter

		cases = [
			({"marital_status": "Single"}, "A"),
			({"marital_status": "Divorced", "num_children": 1}, "H"),
			({"marital_status": "Married"}, "B"),
			({"marital_status": "Married", "spouse_works": 1, "num_children": 2}, "C"),
			# A German commuter with the Gre-1 certificate, married with one income.
			(
				{"marital_status": "Married", "is_cross_border": 1, "residence_country": "DE", "de_gre1": 1},
				"M",
			),
			# An Italian commuter since 2024, single with a child.
			(
				{
					"marital_status": "Single",
					"num_children": 1,
					"is_cross_border": 1,
					"residence_country": "IT",
					"cross_border_start_date": "2024-03-01",
				},
				"U",
			),
		]
		for situation, letter in cases:
			with self.subTest(situation=situation):
				self.assertEqual(tariff_letter(situation), letter)

	def hire(self, **values):
		data = {
			"first_name": "Wizard",
			"last_name": "HiringTest",
			"gender": frappe.db.get_value("Gender", {}, "name"),
			"date_of_birth": "1990-01-01",
			"company": self.company,
			"date_of_joining": "2026-10-01",
			**values,
		}
		return create_employee(data)

	def test_a_hire_records_what_the_payroll_needs(self):
		result = self.hire(
			email="wizard.hiring@example.com",
			mobile="+41 79 000 00 00",
			designation="_Test Wizard Role",
			permit_type="Permit B (Residence)",
			marital_status="Married",
			num_children=2,
			canton="VD",
			residence_canton="GE",
			vacation_days=25,
		)
		employee = frappe.get_doc("Employee", result["employee"])
		self.assertEqual(employee.personal_email, "wizard.hiring@example.com")
		self.assertEqual(employee.prefered_contact_email, "Personal Email")
		self.assertEqual(employee.designation, "_Test Wizard Role")
		self.assertEqual((employee.ch_qst_subject, employee.ch_qst_tariff_letter), (1, "B"))
		# The source tax goes to the canton of residence, the social insurances to the workplace's.
		self.assertEqual((employee.ch_qst_taxation_canton, employee.ch_fiscal_canton), ("GE", "VD"))
		self.assertEqual(employee.ch_payslip_delivery, "Email")
		# 25 days a year from 1 October: 25 x 92 / 365 = 6.3, to the half day.
		allocation = frappe.db.get_value(
			"Leave Allocation",
			result["leave_allocation"],
			["new_leaves_allocated", "docstatus"],
			as_dict=True,
		)
		self.assertEqual((allocation.new_leaves_allocated, allocation.docstatus), (6.5, 1))

	def test_a_hire_keeps_the_half_day_of_the_yearly_vacation(self):
		# Hired on 1 January the whole year counts: 22.5 days a year are 22.5. They were cut to 22 (cint) before the allocation.
		hired = {"permit_type": "Permit C (Settlement)", "canton": "VD", "date_of_joining": "2026-01-01"}
		# a number, and a string as a form or a script may send it
		for sent, allocated in ((22.5, 22.5), ("27.5", 27.5)):
			with self.subTest(vacation_days=sent):
				# the employee is named after the person: one name for each hire
				result = self.hire(**hired, last_name=f"HalfDay{allocated}", vacation_days=sent)
				self.assertEqual(
					frappe.db.get_value(
						"Leave Allocation", result["leave_allocation"], "new_leaves_allocated"
					),
					allocated,
				)

	def test_without_an_email_the_payslip_is_handed_out(self):
		employee = self.hire(permit_type="Permit C (Settlement)", canton="VD")["employee"]
		self.assertEqual(frappe.db.get_value("Employee", employee, "ch_payslip_delivery"), "By Hand")


# //// Neoffice — 2026-09-24: sickness is no quota in Switzerland; an application for it was refused
# //// for lack of an allocation (found by the HR assistant recording "sick from the 22nd to the 26th").
# The Swiss absences as the fleet's French sites carry them (created by this setup on 24.09, then by the theme's
# swiss_absences_added_where_missing patch, which writes these names out).
FLEET_FRENCH_NAMES = {
	"Sick Leave": "Congé Maladie",
	"Accident": "Congé Accident",
	"Military or civil service": "Service Militaire/Civil",
	"Maternity leave": "Congé Maternité",
	"Other-parent leave": "Congé de l'Autre Parent",
}


class TestSwissAbsenceTypes(SiteSafeTestCase):
	needs_company = False  # the leave types are the site's, not a company's

	def test_the_swiss_absences_never_lack_a_balance(self):
		# Looked up as the code does (existing_leave_type: the user's language, the site's, English):
		# on a French site the types carry French names the session's language did not find
		# (StopIteration on prodclone.local, 2026-09-26).
		from hrms.regional.switzerland.setup import (
			SWISS_ABSENCE_TYPES,
			ensure_swiss_leave_types,
			existing_leave_type,
		)

		sick = existing_leave_type("Sick Leave")
		if sick:
			frappe.db.set_value("Leave Type", sick, {"allow_negative": 0, "is_lwp": 0})
		report = ensure_swiss_leave_types()
		for label in SWISS_ABSENCE_TYPES:
			name = existing_leave_type(label)
			self.assertIsNotNone(name, label)
			self.assertEqual(frappe.db.get_value("Leave Type", name, "allow_negative"), 1, name)
		if sick:
			self.assertIn(sick, report["aligned"])
		self.assertEqual(ensure_swiss_leave_types(), {"created": [], "aligned": []})  # idempotent

	def test_whether_an_absence_is_paid_stays_the_company_choice(self):
		from hrms.regional.switzerland.setup import ensure_swiss_leave_types, existing_leave_type

		ensure_swiss_leave_types()
		name = existing_leave_type("Accident")
		frappe.db.set_value("Leave Type", name, {"is_lwp": 1, "allow_negative": 0})
		ensure_swiss_leave_types()
		self.assertEqual(frappe.db.get_value("Leave Type", name, ["is_lwp", "allow_negative"]), (1, 1))

	def test_a_french_site_finds_the_swiss_absences_under_the_names_the_fleet_gave_them(self):
		"""#2759: the French catalogue had no « leave type » entry for these absences, so a French site named
		them in English and did not find « Congé Accident »: running the Swiss setup again on a French site
		made four doubles (9 leave types, then 13)."""
		from hrms.regional.switzerland.setup import (
			SWISS_ABSENCE_TYPES,
			existing_leave_type,
			swiss_absence_type_name,
		)

		lang = frappe.local.lang
		frappe.local.lang = "fr"
		self.addCleanup(setattr, frappe.local, "lang", lang)
		self.assertEqual(
			{label: swiss_absence_type_name(label) for label in SWISS_ABSENCE_TYPES}, FLEET_FRENCH_NAMES
		)
		for label, name in FLEET_FRENCH_NAMES.items():
			if frappe.db.exists("Leave Type", name):  # the fleet's type is found, never doubled
				self.assertEqual(existing_leave_type(label), name)

	def test_vacation_and_the_other_parent_count_working_days(self):
		"""A fortnight off from Monday to Friday is 10 days, not 12; sickness keeps calendar days."""
		from hrms.regional.switzerland.setup import (
			WORKING_DAY_LEAVE_TYPES,
			ensure_swiss_leave_types,
			swiss_absence_type_name,
		)

		ensure_swiss_leave_types()
		for label in WORKING_DAY_LEAVE_TYPES:
			name = next(
				(n for n in (swiss_absence_type_name(label), label) if frappe.db.exists("Leave Type", n)),
				None,
			)
			if name:
				self.assertEqual(frappe.db.get_value("Leave Type", name, "include_holiday"), 0, name)
		sick = swiss_absence_type_name("Sick Leave")
		if frappe.db.exists("Leave Type", sick):
			frappe.db.set_value("Leave Type", sick, "include_holiday", 1)
			ensure_swiss_leave_types()
			self.assertEqual(frappe.db.get_value("Leave Type", sick, "include_holiday"), 1)
