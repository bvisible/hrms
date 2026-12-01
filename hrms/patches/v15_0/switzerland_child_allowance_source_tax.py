# //// Neoffice — added file (no upstream equivalent): the child allowance (3000) enters the base of the source tax on
# //// existing sites.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The family allowances are a periodic element of the income taxed at source (OIS art. 2 al. 3), and the wage type
catalogue has 3000, the child allowance, subject to it. The component the Swiss setup created had « subject to source
tax » off: every person taxed at source who has children had the allowance out of the base, and too little tax withheld.

A Salary Component of wage type 3000 takes the catalogue's value where it still holds the setup's 0. Slips already
submitted stay as they are: the canton's correction of the source tax goes through its own path (a December or exit
correction of the month's tax, AFC circular 45, 7.2).
"""

import frappe

from hrms.regional.switzerland.patch_utils import has_swiss_columns

WAGE_TYPE_CODE = "3000"


def execute():
	if not has_swiss_columns("Salary Component", "ch_wage_type", "ch_subject_to_imp"):
		return
	wage_types = frappe.get_all(
		"Swiss Wage Type", filters={"code": WAGE_TYPE_CODE, "subject_to_imp": 1}, pluck="name"
	)
	if not wage_types:
		return
	for name in frappe.get_all(
		"Salary Component",
		filters={"ch_wage_type": ["in", wage_types], "ch_subject_to_imp": 0},
		pluck="name",
	):
		frappe.db.set_value("Salary Component", name, "ch_subject_to_imp", 1, update_modified=False)
