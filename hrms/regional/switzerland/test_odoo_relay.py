# //// Neoffice — added file (no upstream equivalent): unit tests of the HRMS-side client of the hub's
# //// relay to the certified Odoo that transmits the Swissdec declarations.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""What the relay client sends, refuses and reads back. No site and no network: the hub is a mock.

python -m unittest hrms.regional.switzerland.test_odoo_relay
"""

import json
import unittest
from unittest import mock

import frappe

from hrms.regional.switzerland import constants as relay_constants
from hrms.regional.switzerland import odoo_relay as relay
from hrms.regional.switzerland import source_tax

CREDENTIAL = "TEST-INSTANCE:" + "a" * 64


def employee(**overrides):
	values = {
		"employee_name": "Test Person",
		"ch_avs_number": "756.1234.5678.97",
		"date_of_birth": "1990-03-10",
		"gender": "Female",
		"marital_status": "Single",
		"permanent_address": "Rue du Relais 3\n1950 Sion",
		"ch_nationality": "Switzerland",
		"ch_fiscal_canton": "VS",
		"ch_permit_type": "",
		"date_of_joining": "2026-01-01",
		"ch_work_percentage": 100,
	}
	values.update(overrides)
	return frappe._dict(values)


# The church variants the cantons publish (ESTV tariffs 2026): one only in these, both elsewhere.
NO_CHURCH_AT_SOURCE = {"GE", "NE", "TI", "VD", "VS"}
CHURCH_FOR_EVERYONE = {"JU"}


def published(canton, code, reference_date, tariff_type="SAL"):
	"""Stands in for the imported tariffs of the site (there is no site here)."""
	if canton in NO_CHURCH_AT_SOURCE:
		return code.endswith("N")
	if canton in CHURCH_FOR_EVERYONE:
		return code.endswith("Y")
	return True


class _Case(unittest.TestCase):
	def conf(self, **values):
		patcher = mock.patch.object(relay.frappe, "conf", frappe._dict(values))
		patcher.start()
		self.addCleanup(patcher.stop)

	def setUp(self):
		# `frappe.db` is bound to a site, and there is none here: a stand-in the cases set up.
		self.db = mock.MagicMock()
		for patcher in (
			mock.patch.object(relay, "_", lambda text: text),
			mock.patch.object(relay.frappe, "throw", self._throw),
			mock.patch.object(relay.frappe, "db", self.db),
			mock.patch.object(source_tax, "tariff_code_exists", side_effect=published),
		):
			patcher.start()
			self.addCleanup(patcher.stop)

	@staticmethod
	def _throw(message, exc=Exception):
		raise exc(message)


class TestTheCredential(_Case):
	def test_without_the_credential_the_update_writes_it_is_off(self):
		self.conf()
		self.assertFalse(relay.relay_enabled())

	def test_a_blank_credential_is_no_credential(self):
		self.conf(instance_credential_swissdec_odoo="   ")
		self.assertFalse(relay.relay_enabled())

	def test_the_credential_alone_turns_it_on(self):
		# No site switch any more (15.12.2026): the credential the update writes is the only gate.
		self.conf(instance_credential_swissdec_odoo=CREDENTIAL)
		self.assertTrue(relay.relay_enabled())

	def test_the_retired_site_switch_changes_nothing_whatever_its_value(self):
		# A site_config that still holds the old key: off with it on and no credential, on with it off and the
		# credential.
		self.conf(swissdec_odoo_relay=1)
		self.assertFalse(relay.relay_enabled())
		self.conf(swissdec_odoo_relay=0, instance_credential_swissdec_odoo=CREDENTIAL)
		self.assertTrue(relay.relay_enabled())


class TestTheCall(_Case):
	def setUp(self):
		super().setUp()
		self.conf(instance_credential_swissdec_odoo=CREDENTIAL)

	def answer(self, status=200, body=None):
		response = mock.Mock(status_code=status)
		response.json.return_value = body if body is not None else {"message": {"ok": True}}
		return response

	def test_a_call_carries_the_credential_in_the_header_only(self):
		with mock.patch.object(relay.requests, "post", return_value=self.answer()) as post:
			self.assertEqual(relay.call_relay("status"), {"ok": True})
		url = post.call_args.args[0]
		self.assertEqual(
			url, "https://neoservice.neoffice.me/api/method/neoffice_devops.api.swissdec_relay.status"
		)
		self.assertEqual(post.call_args.kwargs["headers"]["X-Instance-Credential"], CREDENTIAL)
		self.assertEqual(set(post.call_args.kwargs["headers"]), {"X-Instance-Credential", "Accept-Language"})
		self.assertNotIn(CREDENTIAL, json.dumps(post.call_args.kwargs["json"]))
		self.assertNotIn(CREDENTIAL, url)

	def test_the_hub_is_asked_to_answer_in_the_language_of_the_user(self):
		# The hub's refusal lands inside a sentence of ours: both must be in the same language (06.12.2026, a French screen
		# quoted the hub's refusal of a real send in English).
		before = getattr(frappe.local, "lang", None)
		self.addCleanup(setattr, frappe.local, "lang", before or "en")
		for lang in ("fr", "de"):
			frappe.local.lang = lang
			with mock.patch.object(relay.requests, "post", return_value=self.answer()) as post:
				relay.call_relay("status")
			self.assertEqual(post.call_args.kwargs["headers"]["Accept-Language"], lang)

	def test_nothing_is_sent_while_the_relay_is_off(self):
		self.conf()
		with mock.patch.object(relay.requests, "post") as post:
			with self.assertRaises(Exception):
				relay.call_relay("status")
		post.assert_not_called()

	def test_a_hub_address_that_is_not_https_is_refused_before_anything_is_sent(self):
		self.conf(
			instance_credential_swissdec_odoo=CREDENTIAL,
			swissdec_relay_url="http://hub.example",
		)
		with mock.patch.object(relay.requests, "post") as post:
			with self.assertRaises(Exception):
				relay.call_relay("status")
		post.assert_not_called()

	def test_a_refusal_of_the_credential_says_what_to_ask_and_never_shows_it(self):
		body = {"_server_messages": json.dumps([json.dumps({"message": "Invalid instance credential"})])}
		with mock.patch.object(relay.requests, "post", return_value=self.answer(401, body)):
			with self.assertRaises(Exception) as raised:
				relay.call_relay("status")
		self.assertIn("Neoservice", str(raised.exception))
		self.assertNotIn(CREDENTIAL, str(raised.exception))

	def test_a_refusal_of_what_was_asked_says_the_hubs_reason_and_not_that_the_relay_is_off(self):
		body = {
			"_server_messages": json.dumps([json.dumps({"message": "A real transmission is not allowed"})])
		}
		with mock.patch.object(relay.requests, "post", return_value=self.answer(403, body)):
			with self.assertRaises(Exception) as raised:
				relay.call_relay("declare")
		self.assertIn("A real transmission is not allowed", str(raised.exception))
		self.assertNotIn("does not serve", str(raised.exception))

	def test_an_error_of_the_hub_is_shown_by_its_message(self):
		body = {"_server_messages": json.dumps([json.dumps({"message": "A person needs a name"})])}
		with mock.patch.object(relay.requests, "post", return_value=self.answer(417, body)):
			with self.assertRaises(Exception) as raised:
				relay.call_relay("push_payroll")
		self.assertIn("A person needs a name", str(raised.exception))

	def test_a_hub_that_cannot_be_reached_says_nothing_was_sent(self):
		with mock.patch.object(relay.requests, "post", side_effect=relay.requests.ConnectionError("down")):
			with self.assertRaises(Exception) as raised:
				relay.call_relay("status")
		self.assertIn("Nothing was sent", str(raised.exception))


BASIC = ({"code": "1000", "amount": 5000, "component": "Basic"},)


class TestWhoCanGo(_Case):
	def test_a_complete_person_goes(self):
		self.assertIsNone(relay._blocker(employee(), list(BASIC)))

	def test_each_missing_fact_blocks_with_its_reason_and_the_manual_page_that_says_where(self):
		for field, code, expected in (
			("ch_avs_number", "avs", "AVS"),
			("date_of_birth", "birth", "birth"),
			("gender", "gender", "gender"),
			("permanent_address", "address", "address"),
			("ch_nationality", "nationality", "nationality"),
			("ch_fiscal_canton", "canton", "canton"),
		):
			with self.subTest(field=field):
				blocker = relay._blocker(employee(**{field: ""}), list(BASIC))
				self.assertEqual(blocker["code"], code)
				self.assertIn(expected, blocker["reason"])
				self.assertTrue(blocker["help"].startswith(relay.MANUAL), blocker["help"])
				self.assertFalse(blocker["ours"])

	def test_an_earning_without_a_swiss_wage_type_blocks_the_person_and_names_it(self):
		blocker = relay._blocker(employee(), [{"code": "", "amount": 10, "component": "Mystery bonus"}])
		self.assertEqual(blocker["code"], "wage_type")
		self.assertIn("Mystery bonus", blocker["reason"])
		self.assertEqual(blocker["components"], ["Mystery bonus"])
		self.assertIn("catalogue-rubriques", blocker["help"])

	def test_a_foreigner_without_a_permit_is_stopped_with_the_page_that_says_where_to_give_it(self):
		# 07.12.2026: two people of a client had a permit F and S, which the payroll did not offer; their record stayed
		# without one, and the certified payroll refuses a declaration where a foreigner has no residence category.
		blocker = relay._blocker(employee(ch_nationality="France", ch_permit_type=""), list(BASIC))
		self.assertEqual(blocker["code"], "permit")
		self.assertIn("permit", blocker["reason"])
		self.assertIn("configuration-employe", blocker["help"])
		self.assertFalse(blocker["ours"])

	def test_every_permit_the_declaration_knows_lets_a_foreigner_go(self):
		for permit in relay.PERMIT_TO_CATEGORY:
			with self.subTest(permit=permit):
				self.assertIsNone(
					relay._blocker(employee(ch_nationality="Ukraine", ch_permit_type=permit), list(BASIC))
				)

	def test_a_swiss_person_needs_no_permit(self):
		self.assertIsNone(relay._blocker(employee(ch_permit_type=""), list(BASIC)))

	def test_a_wage_the_certified_payroll_does_not_declare_stops_the_person_and_it_is_ours(self):
		# 07.12.2026: an input of 1160 or 1161 was taken and no rule of the certified payroll read it (its AVS base left
		# out 383.20); 1166 and 1167 were refused by the hub. Every hourly worker of a construction client carries them.
		for code in ("1160", "1161", "1166", "1167"):
			with self.subTest(code=code):
				blocker = relay._blocker(
					employee(), [*BASIC, {"code": code, "amount": 412.35, "component": "Vacation " + code}]
				)
				self.assertEqual(blocker["code"], "wage_type_not_declared")
				self.assertIn(code, blocker["reason"])
				self.assertTrue(blocker["ours"])
				self.assertEqual(blocker["help"], "")
				self.assertEqual(blocker["components"], ["Vacation " + code])

	def test_a_nil_amount_of_such_a_wage_stops_nobody(self):
		self.assertIsNone(
			relay._blocker(
				employee(), [*BASIC, {"code": "1166", "amount": 0, "component": "Vacation credit"}]
			)
		)


ALLOWANCES = (
	{"code": "6003", "amount": 352.0, "component": "Lunch allowance"},
	{"code": "6004", "amount": 88.0, "component": "Site allowance"},
)
APPROVED = {
	"lohnausweis_expense_regulation_canton": "VD",
	"lohnausweis_expense_regulation_date": "2025-03-01",
}


class TestTheAllowancesPerDay(_Case):
	"""The allowances a labour agreement pays per day (6003, 6004) are expenses: the certified payroll has no input for
	them, and none is needed for AVS, AC, LAA or IJM. They are in our source tax base unless the company's expense
	regulation is approved by its canton: then the certified payroll would withhold on less than our payslip did."""

	def test_a_person_not_taxed_at_source_goes_and_the_allowances_stay_out(self):
		self.assertIsNone(relay._blocker(employee(), [*BASIC, *ALLOWANCES], {}))

	def test_taxed_at_source_without_an_approved_regulation_the_person_is_ours_to_declare(self):
		for config in (None, {}, {"lohnausweis_expense_regulation_canton": "VD"}):
			with self.subTest(config=config):
				blocker = relay._blocker(source_taxed(), [*BASIC, *ALLOWANCES], config)
				self.assertEqual(blocker["code"], "source_tax_allowances")
				self.assertTrue(blocker["ours"])
				self.assertEqual(blocker["components"], ["Lunch allowance", "Site allowance"])

	def test_taxed_at_source_with_an_approved_regulation_the_person_goes(self):
		self.assertIsNone(relay._blocker(source_taxed(), [*BASIC, *ALLOWANCES], APPROVED))

	def test_the_tariff_is_asked_before_the_allowances(self):
		blocker = relay._blocker(source_taxed(ch_qst_tariff_letter=""), [*BASIC, *ALLOWANCES], None)
		self.assertEqual(blocker["code"], "source_tax_tariff")


def source_taxed(**overrides):
	"""A person living in Lausanne under the tariff A0N (5586: the municipality's BFS number)."""
	values = {
		"ch_nationality": "Portugal",
		"ch_permit_type": "Permit B (Residence)",
		"ch_fiscal_canton": "VD",
		"permanent_address": "Avenue du Test 1\n1004 Lausanne",
		"ch_qst_subject": 1,
		"ch_qst_tariff_letter": "A",
		"ch_qst_num_children": 0,
		"ch_qst_church_tax": 0,
		"ch_qst_taxation_canton": "VD",
		"ch_qst_municipality": "5586",
	}
	values.update(overrides)
	return employee(**values)


class TestASourceTaxedPerson(_Case):
	"""Until 07.12.2026 nobody subject to source tax could leave through the relay: their municipality was not carried,
	and neither were their tariff, children, church nor model, whatever the code said. A client had 10 of its 37 people
	under source tax, so its declaration could not leave at all."""

	def test_with_a_tariff_and_a_municipality_they_go(self):
		self.assertIsNone(relay._blocker(source_taxed(), list(BASIC)))

	def test_without_their_municipality_they_are_stopped_and_the_customer_can_give_it(self):
		blocker = relay._blocker(source_taxed(ch_qst_municipality=""), list(BASIC))
		self.assertEqual(blocker["code"], "source_tax_municipality")
		self.assertIn("municipality", blocker["reason"])
		self.assertFalse(blocker["ours"])
		self.assertIn("configuration-employe#section-impôt-à-la-source", blocker["help"])

	def test_a_municipality_is_its_number_not_its_name(self):
		for value in ("Lausanne", "12345", "55 86"):
			with self.subTest(value=value):
				blocker = relay._blocker(source_taxed(ch_qst_municipality=value), list(BASIC))
				self.assertEqual(blocker["code"], "source_tax_municipality")

	def test_without_a_tariff_letter_they_are_stopped(self):
		blocker = relay._blocker(source_taxed(ch_qst_tariff_letter=""), list(BASIC))
		self.assertEqual(blocker["code"], "source_tax_tariff")
		self.assertFalse(blocker["ours"])

	def test_a_tariff_the_certified_payroll_does_not_have_is_ours_to_declare(self):
		blocker = relay._blocker(source_taxed(ch_qst_tariff_letter="V"), list(BASIC))
		self.assertEqual(blocker["code"], "source_tax_tariff")
		self.assertIn("V", blocker["reason"])
		self.assertTrue(blocker["ours"])
		self.assertEqual(blocker["help"], "")

	def test_a_predefined_category_needs_no_tariff_letter(self):
		self.assertIsNone(
			relay._blocker(
				source_taxed(ch_qst_tariff_letter="", ch_qst_predefined_category="NON"), list(BASIC)
			)
		)

	def test_a_cross_border_commuter_needs_no_municipality(self):
		person = source_taxed(
			ch_nationality="France", ch_permit_type="Permit G (Cross-border)", ch_qst_municipality=""
		)
		self.assertIsNone(relay._blocker(person, list(BASIC)))

	def test_they_are_declared_with_their_tariff_children_church_model_and_municipality(self):
		contract = relay._contract_of(
			source_taxed(
				ch_fiscal_canton="BE",
				ch_qst_taxation_canton="BE",
				ch_qst_municipality="351",
				ch_qst_tariff_letter="B",
				ch_qst_num_children=2,
				ch_qst_church_tax=1,
			),
			5000,
			"2026-11-01",
		)
		self.assertEqual(
			{key: contract.get(key) for key in relay._source_tax_fields(source_taxed(), False, "2026-11-01")},
			{
				"l10n_ch_has_withholding_tax": True,
				"l10n_ch_is_model": "monthly",  # Bern takes the monthly model
				"children": 2,
				"l10n_ch_church_tax": True,
				"l10n_ch_tax_scale_type": "TaxAtSourceCode",
				"l10n_ch_tax_scale": "B",
				"l10n_ch_municipality": "351",
			},
		)
		self.assertEqual(contract["l10n_ch_canton"], "BE")
		self.assertEqual(contract["l10n_ch_residence_category"], "annual-B")

	def test_a_canton_of_the_annual_model_is_declared_yearly(self):
		self.assertEqual(
			relay._source_tax_fields(source_taxed(), False, "2026-11-01")["l10n_ch_is_model"], "yearly"
		)

	def test_a_church_member_where_the_canton_levies_no_church_tax_is_declared_on_the_code_it_publishes(self):
		# 07.12.2026, through the relay to the certified payroll's test company: B2Y in Vaud was refused, the canton
		# publishes B2N only, and our own payslip withholds on B2N (effective_tariff_code).
		for canton in sorted(NO_CHURCH_AT_SOURCE):
			with self.subTest(canton=canton):
				fields = relay._source_tax_fields(
					source_taxed(ch_qst_taxation_canton=canton, ch_qst_church_tax=1), False, "2026-11-01"
				)
				self.assertIs(fields["l10n_ch_church_tax"], False)

	def test_where_the_canton_levies_the_church_tax_for_everyone_it_is_declared(self):
		fields = relay._source_tax_fields(
			source_taxed(ch_fiscal_canton="JU", ch_qst_taxation_canton="JU", ch_qst_church_tax=0),
			False,
			"2026-11-01",
		)
		self.assertIs(fields["l10n_ch_church_tax"], True)

	def test_more_than_nine_children_are_declared_as_the_tariff_counts_them(self):
		fields = relay._source_tax_fields(source_taxed(ch_qst_num_children=11), False, "2026-11-01")
		self.assertEqual(fields["children"], 9)

	def test_a_predefined_category_is_declared_as_such(self):
		fields = relay._source_tax_fields(
			source_taxed(ch_qst_tariff_letter="", ch_qst_predefined_category="NOY"), False, "2026-11-01"
		)
		self.assertEqual(fields["l10n_ch_tax_scale_type"], "CategoryPredefined")
		self.assertEqual(fields["l10n_ch_pre_defined_tax_scale"], "NOY")
		self.assertNotIn("l10n_ch_tax_scale", fields)

	def test_a_cross_border_commuter_is_declared_without_a_municipality(self):
		fields = relay._source_tax_fields(
			source_taxed(ch_permit_type="Permit G (Cross-border)"), True, "2026-11-01"
		)
		self.assertNotIn("l10n_ch_municipality", fields)
		self.assertTrue(fields["l10n_ch_has_withholding_tax"])

	def test_a_person_not_subject_says_so(self):
		# The contract in the certified payroll may hold the source tax of an earlier month.
		contract = relay._contract_of(employee(), 5000, "2026-11-01")
		self.assertIs(contract["l10n_ch_has_withholding_tax"], False)
		self.assertNotIn("l10n_ch_tax_scale", contract)
		self.assertNotIn("l10n_ch_municipality", contract)

	def test_every_new_permit_is_declared_with_its_residence_category(self):
		for permit, category in (
			("Permit F (Provisionally admitted)", "ProvisionallyAdmittedForeigners-F"),
			("Permit N (Asylum seeker)", "asylumSeeker-N"),
			("Permit S (Protection)", "needForProtection-S"),
			(
				"Permit Ci (Spouse of an international official)",
				"ResidentForeignNationalWithGainfulEmployment-Ci",
			),
		):
			with self.subTest(permit=permit):
				contract = relay._contract_of(source_taxed(ch_permit_type=permit), 5000, "2026-11-01")
				self.assertEqual(contract["l10n_ch_residence_category"], category)
		self.assertTrue(
			set(relay.PERMIT_TO_CATEGORY) <= set(relay_constants.PERMIT_TYPES),
			"a permit the relay maps that the employee record cannot hold",
		)


class TestWhatIsSent(_Case):
	def build(self, person=None, earnings=None, slips=None):
		earnings = (
			earnings
			if earnings is not None
			else [
				{"code": "1000", "amount": 4000.0, "component": "Basic"},
				{"code": "1180", "amount": 300.0, "component": "13th"},
				{"code": "1181", "amount": 200.0, "component": "13th paid"},
				{"code": "6000", "amount": 50.0, "component": "Expenses"},
			]
		)
		patches = (
			mock.patch.object(
				relay.frappe,
				"get_all",
				return_value=slips or [frappe._dict(employee="EMP-1", net_pay=3900.0)],
			),
			mock.patch.object(relay.frappe, "get_doc", return_value=person or employee()),
			mock.patch.object(relay, "earnings_of_month", return_value=earnings),
		)
		self.db.get_value.side_effect = lambda dt, *a, **k: "ch" if dt == "Country" else 5000
		for patcher in patches:
			patcher.start()
			self.addCleanup(patcher.stop)
		return relay.build_people("Test Company", 2026, 11)

	def test_the_amounts_go_under_their_swissdec_wage_type_and_the_ones_that_map_together_are_added(self):
		people, blocked, nets = self.build()
		self.assertEqual(blocked, [])
		inputs = {row["code"]: row["amount"] for row in people[0]["inputs"]}
		self.assertEqual(inputs["WT_1000"], 4000.0)
		self.assertEqual(inputs["WT_1200"], 500.0)  # 1180 and 1181 are both the 13th month
		self.assertNotIn("WT_6000", inputs)  # expenses are not wages

	def test_the_identity_goes_with_the_amounts(self):
		(person,), _blocked, nets = self.build()
		self.assertEqual(person["avs_number"], "756.1234.5678.97")
		self.assertEqual(
			person["employee"],
			{"name": "Test Person", "birthday": "1990-03-10", "sex": "female", "marital": "single"},
		)
		self.assertEqual(person["nationality"], "CH")
		contract = person["contract"]
		self.assertEqual(
			(contract["private_street"], contract["private_zip"], contract["private_city"]),
			("Rue du Relais 3", "1950", "Sion"),
		)
		self.assertEqual(contract["l10n_ch_canton"], "VS")
		self.assertEqual(contract["wage_type"], "monthly")
		self.assertEqual(nets, {"756.1234.5678.97": 3900.0})

	def test_the_certified_payroll_adds_no_vacation_holiday_or_13th_pay_of_its_own(self):
		# 07.12.2026: a contract it creates pays 8.33 % of vacation and 4 % of public holidays on the hours each month;
		# an hourly person sent with 4 200.- came out with 4 717.85 of gross. Our payslip sends those amounts itself.
		(person,), _b, _n = self.build(earnings=[{"code": "1005", "amount": 4200.0, "component": "Hours"}])
		contract = person["contract"]
		self.assertEqual(contract["l10n_ch_contractual_holidays_rate"], 0)
		self.assertEqual(contract["l10n_ch_contractual_public_holidays_rate"], 0)
		for flag in ("l10n_ch_contractual_vacation_pay", "l10n_ch_thirteen_month", "l10n_ch_14th_month"):
			self.assertIs(contract[flag], False, flag)

	def test_a_cross_border_commuter_is_declared_from_abroad(self):
		(person,), _b, _n = self.build(person=employee(ch_permit_type="Permit G (Cross-border)"))
		self.assertEqual(person["contract"]["l10n_ch_canton"], "EX")
		self.assertEqual(person["contract"]["l10n_ch_residence_category"], "crossBorder-G")
		self.assertIs(person["contract"]["l10n_ch_cross_border_commuter"], True)

	def test_a_person_who_cannot_go_is_reported_and_not_sent(self):
		people, blocked, _nets = self.build(person=employee(ch_avs_number=""))
		self.assertEqual(people, [])
		self.assertEqual(blocked[0]["employee"], "EMP-1")
		self.assertEqual(blocked[0]["employee_name"], "Test Person")
		self.assertEqual(blocked[0]["code"], "avs")
		self.assertIn("AVS", blocked[0]["reason"])

	def test_the_allowances_per_day_are_not_sent_and_the_company_says_whether_they_are_taxed_at_source(self):
		earnings = [{"code": "1005", "amount": 4200.0, "component": "Hours"}, *ALLOWANCES]
		with mock.patch.object(relay, "get_company_payroll_config", return_value=APPROVED) as config:
			(person,), blocked, _n = self.build(person=source_taxed(), earnings=earnings)
		config.assert_called_once_with("Test Company")
		self.assertEqual(blocked, [])
		self.assertEqual(person["inputs"], [{"code": "WT_1005", "amount": 4200.0}])
		with mock.patch.object(relay, "get_company_payroll_config", return_value=None):
			people, blocked, _n = relay.build_people("Test Company", 2026, 11)
		self.assertEqual(people, [])
		self.assertEqual(blocked[0]["code"], "source_tax_allowances")

	def test_no_secret_and_no_instance_name_is_in_what_a_person_carries_to_the_hub(self):
		(person,), _b, _n = self.build()
		self.assertNotIn("company_id", person["contract"])
		self.assertNotIn(CREDENTIAL, json.dumps(person))


PERSON = {"avs_number": "756.1234.5678.97", "_employee": "EMP-1", "inputs": []}


class TestPushingAMonth(_Case):
	def push(self, results):
		sent = {}

		def call(method, payload=None):
			sent[method] = payload
			return {"results": results}

		with mock.patch.object(
			relay, "build_people", return_value=([dict(PERSON)], [], {"756.1234.5678.97": 3900.0})
		):
			with mock.patch.object(relay, "call_relay", side_effect=call):
				return relay.push_month("Test Company", 2026, 11), sent

	def test_our_own_employee_name_never_leaves_the_instance(self):
		_answer, sent = self.push([{"avs_number": "756.1234.5678.97", "ok": True, "lines": []}])
		self.assertNotIn("_employee", json.dumps(sent["push_payroll"]))

	def test_a_net_that_agrees_is_pushed_and_a_net_that_does_not_is_marked(self):
		lines = [{"code": "NET", "name": "Net", "total": 3900.0}]
		answer, _s = self.push([{"avs_number": "756.1234.5678.97", "ok": True, "lines": lines}])
		self.assertFalse(answer["pushed"][0]["differs"])
		lines = [{"code": "NET", "name": "Net", "total": 3871.5}]
		answer, _s = self.push([{"avs_number": "756.1234.5678.97", "ok": True, "lines": lines}])
		self.assertTrue(answer["pushed"][0]["differs"])
		self.assertEqual(answer["pushed"][0]["difference"], -28.5)

	def test_a_payslip_already_validated_there_is_counted_as_closed_not_as_a_failure(self):
		answer, _s = self.push(
			[{"avs_number": "756.1234.5678.97", "ok": False, "closed": True, "reason": "closed"}]
		)
		self.assertEqual((len(answer["closed"]), len(answer["failed"])), (1, 0))

	def test_a_refusal_is_a_failure_with_its_reason(self):
		answer, _s = self.push(
			[{"avs_number": "756.1234.5678.97", "ok": False, "reason": "A person needs a name"}]
		)
		self.assertEqual(answer["failed"][0]["reason"], "A person needs a name")

	def test_the_people_taxed_at_source_are_counted_so_that_the_month_declares_its_source_tax(self):
		taxed = {**PERSON, "contract": {"l10n_ch_has_withholding_tax": True}}
		untaxed = {
			**PERSON,
			"avs_number": "756.0000.0000.02",
			"contract": {"l10n_ch_has_withholding_tax": False},
		}
		with (
			mock.patch.object(relay, "build_people", return_value=([taxed, untaxed], [], {})),
			mock.patch.object(relay, "call_relay", return_value={"results": []}),
		):
			self.assertEqual(relay.push_month("Test Company", 2026, 11)["source_taxed"], 1)

	def test_a_company_is_pushed_a_few_people_at_a_time_and_every_answer_is_read(self):
		# 07.12.2026: the certified payroll takes about 3.5 s a person and the hub answers within 120 s; a company of 37
		# people in one call was cut off half-way.
		people = [
			{**PERSON, "avs_number": f"756.0000.0000.{n:02d}", "_employee": f"EMP-{n}"} for n in range(17)
		]
		sizes = []

		def call(method, payload=None):
			sizes.append(len(payload["people"]))
			return {
				"results": [
					{"avs_number": person["avs_number"], "ok": False, "closed": True}
					for person in payload["people"]
				]
			}

		with (
			mock.patch.object(relay, "build_people", return_value=(people, [], {})),
			mock.patch.object(relay, "call_relay", side_effect=call),
		):
			answer = relay.push_month("Test Company", 2026, 11)
		self.assertEqual(sizes, [relay.PUSH_BATCH, relay.PUSH_BATCH, 17 - 2 * relay.PUSH_BATCH])
		self.assertEqual({row["employee"] for row in answer["closed"]}, {f"EMP-{n}" for n in range(17)})
		self.assertLessEqual(relay.PUSH_BATCH * 3.5, 60, "a call must stay well within the hub's 120 s")


READY = {"blocked": [], "people": 1, "manual": relay.MANUAL_DECLARATION}


class TestReadiness(_Case):
	def test_a_person_blocked_in_two_months_is_listed_in_each_and_the_others_count_as_ready(self):
		blocked = {
			"employee": "EMP-2",
			"employee_name": "B Person",
			**relay._blocking("avs", "No AVS number"),
		}

		def build(company, year, month):
			return [dict(PERSON)], [dict(blocked)], {}

		with mock.patch.object(relay, "build_people", side_effect=build):
			answer = relay.readiness("Test Company", 2026, "Monthly", 2, months=[1, 2])
		self.assertEqual([row["period"] for row in answer["blocked"]], ["2026-01", "2026-02"])
		self.assertEqual(answer["people"], 1)
		self.assertEqual(answer["manual"], relay.MANUAL_DECLARATION)

	def test_a_send_is_refused_where_no_month_holds_a_submitted_slip(self):
		self.db.exists.return_value = False
		with self.assertRaises(Exception) as refused:
			relay.check_before_sending("Test Company", 2026, "Monthly", 4)
		self.assertIn("nothing to send", str(refused.exception))

	def test_before_sending_only_the_months_with_slips_are_checked(self):
		self.db.exists.side_effect = lambda doctype, filters: str(filters["start_date"][1]) in (
			"2026-02-01",
			"2026-04-01",
		)
		with mock.patch.object(relay, "readiness", return_value=dict(READY)) as check:
			self.assertEqual(relay.check_before_sending("Test Company", 2026, "Monthly", 4), READY)
		self.assertEqual(check.call_args.kwargs["months"], [2, 4])

	def test_it_reads_this_instance_only(self):
		with (
			mock.patch.object(relay, "build_people", return_value=([], [], {})),
			mock.patch.object(relay, "call_relay") as call,
		):
			relay.readiness("Test Company", 2026, "Monthly", 1, months=[1])
		call.assert_not_called()


class TestDeclaring(_Case):
	def month(self, **overrides):
		base = {"period": "2026-11", "pushed": [], "closed": [], "failed": [], "blocked": []}
		base.update(overrides)
		return base

	def run_transmit(
		self,
		pushed,
		sent=None,
		test=True,
		declaration_type="Monthly",
		source_tax=False,
		declared=frozenset(),
		source_tax_answer=None,
	):
		calls = []

		def call(method, payload=None):
			calls.append((method, payload))
			if method == "declare_source_tax":
				if isinstance(source_tax_answer, Exception):
					raise source_tax_answer
				return source_tax_answer or {"sent": True, "report": 7, "declaration": 12, "warnings": []}
			return sent or {"sent": True, "report": 4, "declaration": 9, "warnings": []}

		self.db.exists.return_value = True
		with (
			mock.patch.object(relay, "readiness", return_value=dict(READY)),
			mock.patch.object(relay, "push_month", return_value=pushed),
			mock.patch.object(relay, "call_relay", side_effect=call),
		):
			return (
				relay.transmit_through_relay(
					"Test Company",
					2026,
					declaration_type,
					11,
					test=test,
					source_tax=source_tax,
					declared_months=declared,
				),
				calls,
			)

	def test_the_annual_declaration_covers_the_year_and_a_monthly_one_stops_at_its_month(self):
		self.assertEqual(relay.months_of("Year-End", 2026, None), list(range(1, 13)))
		self.assertEqual(relay.months_of("Monthly", 2026, 6), [1, 2, 3, 4, 5, 6])

	def test_a_declaration_without_any_submitted_slip_says_there_is_nothing_to_send(self):
		self.db.exists.return_value = False
		with mock.patch.object(relay, "call_relay") as call:
			with self.assertRaises(Exception) as raised:
				relay.transmit_through_relay("Test Company", 2026, "Monthly", 3, test=True)
		self.assertIn("nothing to send", str(raised.exception))
		call.assert_not_called()

	def test_a_person_blocked_in_a_later_month_stops_everything_before_anything_leaves(self):
		blocked = {
			"employee": "EMP-1",
			"employee_name": "A Person",
			**relay._blocking("avs", "No AVS number"),
		}

		def build(company, year, month):
			return ([dict(PERSON)], [], {}) if month < 3 else ([], [dict(blocked)], {})

		self.db.exists.return_value = True
		with (
			mock.patch.object(relay, "build_people", side_effect=build),
			mock.patch.object(relay, "push_month") as push,
			mock.patch.object(relay, "call_relay") as call,
		):
			answer = relay.transmit_through_relay("Test Company", 2026, "Monthly", 3, test=True)
		self.assertFalse(answer["sent"])
		self.assertEqual(answer["blocked"][0]["employee_name"], "A Person")
		self.assertEqual(answer["blocked"][0]["period"], "2026-03")
		self.assertTrue(answer["blocked"][0]["help"])
		# January and February were fine: they did not leave either.
		push.assert_not_called()
		call.assert_not_called()

	def test_nothing_is_declared_while_the_certified_payroll_refused_somebody_and_the_refusal_is_listed(self):
		failed = [{"employee": "EMP-1", "avs_number": "x", "reason": "The partner number is not valid"}]
		self.db.get_value.return_value = "A Person"
		result, calls = self.run_transmit(self.month(failed=failed))
		self.assertFalse(result["sent"])
		self.assertEqual(
			(result["blocked"][0]["employee_name"], result["blocked"][0]["code"]), ("A Person", "refused")
		)
		self.assertIn("The partner number is not valid", result["blocked"][0]["reason"])
		self.assertNotIn("declare", [method for method, _payload in calls])

	def test_a_clean_push_is_declared_in_test_mode_by_default_and_the_declaration_is_followed_by_its_id(self):
		result, calls = self.run_transmit(self.month())
		declare = next(payload for method, payload in calls if method == "declare")
		self.assertEqual(declare, {"year": 2026, "month": 11, "test": 1})
		self.assertTrue(result["sent"])
		# The id says it was a test: a later real declaration must not count this one's months as sent.
		self.assertEqual(result["transmission_id"], "odoo:9|test")
		self.assertEqual(relay.parse_transmission(result["transmission_id"])["annual"], 9)
		self.assertEqual(result["final_status"], "Transmitted")

	def test_a_real_send_is_asked_as_real_and_the_hub_decides(self):
		_result, calls = self.run_transmit(self.month(), test=False)
		self.assertEqual(next(payload for method, payload in calls if method == "declare")["test"], 0)

	def test_a_declaration_the_certified_payroll_did_not_send_is_an_error_with_its_warnings(self):
		with self.assertRaises(Exception) as raised:
			self.run_transmit(
				self.month(),
				sent={"sent": False, "report": 4, "declaration": None, "warnings": "missing member number"},
			)
		self.assertIn("missing member number", str(raised.exception))

	def test_a_monthly_declaration_with_source_tax_declares_the_source_tax_of_its_month(self):
		# 07.12.2026: the annual report the certified payroll declares carries no source tax; the canton never received it.
		result, calls = self.run_transmit(self.month(source_taxed=2), source_tax=True)
		self.assertIn(("declare_source_tax", {"year": 2026, "month": 11, "test": 1}), calls)
		self.assertEqual(result["transmission_id"], "odoo:9|11=12|test")
		self.assertEqual(result["response_message"], "Sent as a test")
		self.assertIn("source tax 11/2026 declared (test)", result["transmission_log"])

	def test_a_real_send_declares_its_source_tax_as_real_and_its_id_has_no_test_mark(self):
		result, calls = self.run_transmit(self.month(source_taxed=1), source_tax=True, test=False)
		self.assertIn(("declare_source_tax", {"year": 2026, "month": 11, "test": 0}), calls)
		self.assertEqual(result["transmission_id"], "odoo:9|11=12")

	def test_no_source_tax_report_leaves_without_anybody_taxed_at_source_or_with_the_box_unticked(self):
		for pushed, ticked in ((self.month(source_taxed=0), True), (self.month(source_taxed=3), False)):
			result, calls = self.run_transmit(pushed, source_tax=ticked)
			self.assertNotIn("declare_source_tax", [method for method, _payload in calls])
			self.assertEqual(result["transmission_id"], "odoo:9|test")

	def test_a_month_an_earlier_declaration_already_sent_is_never_sent_to_the_canton_again(self):
		result, calls = self.run_transmit(self.month(source_taxed=2), source_tax=True, declared={11})
		self.assertNotIn("declare_source_tax", [method for method, _payload in calls])
		self.assertIn("already sent", result["transmission_log"])

	def test_an_annual_declaration_sends_no_month_of_source_tax_and_names_those_never_declared(self):
		result, calls = self.run_transmit(
			self.month(source_taxed=1),
			declaration_type="Year-End",
			source_tax=True,
			declared=set(range(1, 11)),
		)
		self.assertNotIn("declare_source_tax", [method for method, _payload in calls])
		self.assertEqual(next(payload for method, payload in calls if method == "declare")["month"], 12)
		self.assertIn("11/2026, 12/2026", result["response_message"])
		self.assertEqual(result["transmission_id"], "odoo:9|test")

	def test_a_refused_source_tax_keeps_the_annual_declaration_that_left_and_says_why(self):
		for answer in (
			Exception("The certified payroll answered: no source-tax institution for VD"),
			{"sent": False, "report": 7, "declaration": None, "warnings": "no source-tax institution for VD"},
		):
			result, _calls = self.run_transmit(
				self.month(source_taxed=1), source_tax=True, source_tax_answer=answer
			)
			self.assertTrue(result["sent"])
			self.assertEqual(result["transmission_id"], "odoo:9|test")
			self.assertIn("did not leave", result["response_message"])
			self.assertIn("no source-tax institution for VD", result["response_message"])
			self.assertIn("source tax 11/2026: not sent", result["transmission_log"])

	def test_a_difference_of_net_is_written_in_the_log(self):
		differing = {
			"employee": "EMP-1",
			"our_net": 3900.0,
			"certified_net": 3871.5,
			"difference": -28.5,
			"differs": True,
		}
		result, _c = self.run_transmit(self.month(pushed=[differing]))
		self.assertIn("-28.5", result["transmission_log"])


class TestReadingTheAnswer(_Case):
	def status(self, state, results):
		with mock.patch.object(
			relay, "call_relay", return_value={"state": state, "swissdec_id": "abc", "results": results}
		):
			return relay.check_relay_status("odoo:9")

	def test_a_declaration_still_running_stays_transmitted(self):
		self.assertEqual(self.status("plausibility", [])["status"], "Transmitted")

	def test_every_institution_accepting_makes_it_accepted(self):
		results = [{"domain": "AHV-AVS", "general_state": "Success", "code": "", "message": ""}]
		self.assertEqual(self.status("finished", results)["status"], "Accepted")

	def test_one_institution_refusing_makes_it_rejected_with_its_sentence(self):
		results = [
			{"domain": "AHV-AVS", "general_state": "Success", "code": "", "message": ""},
			{
				"domain": "UVG-LAA",
				"general_state": "Error",
				"code": "NOT_accepted",
				"message": "The partner number is not valid",
			},
		]
		answer = self.status("finished", results)
		self.assertEqual(answer["status"], "Rejected")
		self.assertIn("The partner number is not valid", answer["message"])
		self.assertEqual(answer["declaration_id"], "abc")


ACCEPTED = {
	"state": "finished",
	"swissdec_id": "abc",
	"results": [{"domain": "AHV-AVS", "general_state": "Success", "code": "", "message": ""}],
}


class TestReadingAllParts(_Case):
	def parts(self, answers):
		with mock.patch.object(
			relay, "call_relay", side_effect=lambda method, payload: answers[payload["declaration"]]
		) as call:
			return relay.check_relay_status("odoo:9|11=12|test"), call

	def test_the_source_tax_of_the_month_is_followed_with_the_annual_declaration(self):
		source_tax = {
			"state": "finished",
			"swissdec_id": "def",
			"results": [{"domain": "QST_VD", "general_state": "Success", "code": "", "message": ""}],
		}
		answer, call = self.parts({9: ACCEPTED, 12: source_tax})
		self.assertEqual(answer["status"], "Accepted")
		self.assertEqual(answer["declaration_id"], "abc")
		self.assertIn("QST_VD", answer["message"])
		self.assertEqual([c.args[1]["declaration"] for c in call.call_args_list], [9, 12])

	def test_a_source_tax_still_running_keeps_the_declaration_transmitted(self):
		answer, _call = self.parts({9: ACCEPTED, 12: {"state": "plausibility", "results": []}})
		self.assertEqual(answer["status"], "Transmitted")

	def test_a_canton_refusing_the_source_tax_rejects_the_declaration_with_its_sentence(self):
		refused = {
			"state": "finished",
			"results": [
				{
					"domain": "QST_VD",
					"general_state": "Error",
					"code": "NOT_accepted",
					"message": "Unknown DPI",
				}
			],
		}
		answer, _call = self.parts({9: ACCEPTED, 12: refused})
		self.assertEqual(answer["status"], "Rejected")
		self.assertIn("Unknown DPI", answer["message"])

	def test_a_transmission_id_of_before_reads_as_an_annual_declaration_alone(self):
		self.assertEqual(relay.parse_transmission("odoo:9"), {"annual": 9, "source_tax": {}, "test": False})

	def test_only_a_transmission_id_made_by_the_relay_is_read_from_the_relay(self):
		self.assertTrue(relay.is_relay_transmission("odoo:9"))
		self.assertFalse(relay.is_relay_transmission("TX-123"))
		self.assertFalse(relay.is_relay_transmission(None))


class TestMonthsAlreadyDeclared(_Case):
	def declared(self, rows, test=True, part_status="Accepted"):
		with (
			mock.patch.object(
				relay.frappe, "get_all", return_value=[frappe._dict(row) for row in rows]
			) as get_all,
			mock.patch.object(relay, "_part_status", return_value={"status": part_status}) as part,
		):
			months = relay.declared_source_tax_months("Test Company", "2026", test, exclude="SDD-9")
		return months, get_all, part

	def test_a_month_sent_in_the_same_mode_counts_and_a_test_never_counts_for_a_real_send(self):
		rows = [
			{"transmission_id": "odoo:4|10=5|test", "status": "Accepted"},
			{"transmission_id": "odoo:6|11=7", "status": "Transmitted"},
			{"transmission_id": "odoo:2", "status": "Accepted"},
		]
		self.assertEqual(self.declared(rows, test=True)[0], {10})
		self.assertEqual(self.declared(rows, test=False)[0], {11})

	def test_the_declaration_being_sent_is_not_read_as_an_earlier_one(self):
		_months, get_all, _part = self.declared([])
		self.assertEqual(get_all.call_args.kwargs["filters"]["name"], ["!=", "SDD-9"])

	def test_a_rejected_declaration_counts_the_months_whose_own_source_tax_was_not_refused(self):
		rows = [{"transmission_id": "odoo:4|10=5", "status": "Rejected"}]
		months, _get_all, part = self.declared(rows, test=False, part_status="Accepted")
		self.assertEqual(months, {10})
		part.assert_called_once_with(5)
		self.assertEqual(self.declared(rows, test=False, part_status="Rejected")[0], set())


if __name__ == "__main__":
	unittest.main()
