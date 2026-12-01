# //// Neoffice — added file (no upstream equivalent): the allowances per day of a labour agreement
# //// (daily_allowances.py), pinned by a payslip of a Vaud construction company: 20 lunches at 17.- and 20 days on a
# //// site at 4.-.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import unittest

from hrms.regional.switzerland import daily_allowances as da

TABLE = [
	{"wage_type": "6003", "amount": 17.0, "valid_from": "2026-01-01"},
	{"wage_type": "6004", "amount": 4.0, "valid_from": "2026-01-01", "valid_to": "2026-12-31"},
	{"wage_type": "6004", "amount": 6.5, "valid_from": "2027-01-01", "valid_to": "2027-12-31"},
	{"wage_type": "6004", "amount": 9.0, "valid_from": "2028-01-01"},
]


class TestDailyAllowances(unittest.TestCase):
	def test_the_amount_of_the_day_of_its_period(self):
		self.assertEqual(da.amount_per_day(TABLE, "6004", "2026-04-30"), 4.0)
		self.assertEqual(da.amount_per_day(TABLE, "6004", "2027-04-30"), 6.5)
		self.assertEqual(da.amount_per_day(TABLE, "6004", "2031-04-30"), 9.0)
		self.assertIsNone(da.amount_per_day(TABLE, "6070", "2026-04-30"))

	def test_priced_days_and_what_no_rule_prices(self):
		lines = [
			{"key": "a", "employee": "E1", "wage_type_code": "6003", "days": 20, "reason": "Repas"},
			{"key": "b", "employee": "E1", "wage_type_code": "6004", "days": 20},
			{"key": "c", "employee": "E2", "wage_type_code": "6003", "days": 12},
		]
		rules = {"E1": {"daily_allowances": TABLE}}
		priced, unpriced = da.price(lines, "2026-04-30", rules.get)
		self.assertEqual(
			[(p["key"], p["amount"], p["reason"]) for p in priced],
			[("a", 340.0, "Repas: 20 x 17.00"), ("b", 80.0, "20 x 4.00")],
		)
		self.assertEqual([(u["key"], u["why"]) for u in unpriced], [("c", "no_confirmed_amount")])

	def test_out_of_the_source_tax_only_with_an_approved_regulation(self):
		rows = [("1000", 5458.0), ("6003", 340.0), ("6004", 80.0)]
		self.assertEqual(da.out_of_source_tax(rows, {}), 0.0)
		approved = {
			"lohnausweis_expense_regulation_canton": "VD",
			"lohnausweis_expense_regulation_date": "2026-01-15",
		}
		self.assertEqual(da.out_of_source_tax(rows, approved), 420.0)
