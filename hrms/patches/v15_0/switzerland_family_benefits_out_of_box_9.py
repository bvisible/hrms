# //// Neoffice — added file (no upstream equivalent): the contribution to the supplementary benefits for
# //// families (5025) leaves box 9 of the salary certificate on existing sites.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""5025, the contribution to a canton's supplementary benefits for families (VD LPCFam), goes neither in box 9
nor in box 10.1 of the salary certificate (AFC/CSI FAQ on the certificate, 9.2): the catalogue had it in box 9.

The wage type row takes the catalogue's position: it is reference data. A Salary Component of that wage type
takes it only where it still holds box 9, the old position: a position a client chose stays.
"""

import frappe

from hrms.regional.switzerland.patch_utils import has_swiss_columns

WAGE_TYPE = "CH-WT-5025"


def execute():
	if frappe.db.exists("Swiss Wage Type", WAGE_TYPE):
		frappe.db.set_value("Swiss Wage Type", WAGE_TYPE, "lohnausweis_position", "", update_modified=False)
	if not has_swiss_columns("Salary Component", "ch_wage_type", "ch_lohnausweis_position"):
		return
	for name in frappe.get_all(
		"Salary Component", filters={"ch_wage_type": WAGE_TYPE, "ch_lohnausweis_position": "9"}, pluck="name"
	):
		frappe.db.set_value("Salary Component", name, "ch_lohnausweis_position", "", update_modified=False)
