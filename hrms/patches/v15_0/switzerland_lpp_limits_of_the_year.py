# //// Neoffice — added file (no upstream equivalent): the legal LPP limits a company's Swiss configuration shows
# //// become the ones of the year (neoffice-maintenance#4377).
# Copyright (c) 2027, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""The form writes the legal limits into every new configuration, and nothing changed them when the law did.

The payroll no longer needs this: it takes the limits of the year of the salary wherever the configuration holds
the legal ones of another year (utils.get_limit_of_the_year). This makes the screen say what the payroll applies.
An amount that was never a legal limit is the company's own, and stays."""

import frappe
from frappe.utils import getdate

from hrms.regional.switzerland.constants import YEARLY_CONSTANTS, get_yearly_constants

DOCTYPE = "Swiss Social Insurance Config"
LIMITS = (
	"lpp_entry_threshold",
	"lpp_coordination_deduction",
	"lpp_minimum_insured_salary",
	"lpp_maximum_coordinated_salary",
	"ac_annual_ceiling",
	"laa_insurable_salary_cap",
)


def execute():
	of_the_year = get_yearly_constants(getdate().year)
	for field in LIMITS:
		others = {yearly[field] for yearly in YEARLY_CONSTANTS.values()} - {of_the_year[field]}
		if others and frappe.db.has_column(DOCTYPE, field):
			frappe.db.set_value(
				DOCTYPE, {field: ("in", sorted(others))}, field, of_the_year[field], update_modified=False
			)
