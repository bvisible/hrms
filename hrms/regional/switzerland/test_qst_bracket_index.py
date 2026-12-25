# //// Neoffice — added file (no upstream equivalent): the brackets of one tariff are found by an index (neoffice-maintenance#3633).
"""An import first deletes the brackets the canton had, by `parent_tariff`. With no index on it each canton read the 2.8
million rows of the table: over a minute each, 26 times. An index made by hand did not last: Frappe drops, at the next
sync of the DocType, the index of a field that does not ask for one. So the DocType asks for it.
"""

import json

import frappe
from frappe.database.mariadb.schema import MariaDBTable
from frappe.model.meta import Meta
from frappe.tests.utils import FrappeTestCase

DEFINITION = ("payroll", "doctype", "swiss_qst_tariff_bracket", "swiss_qst_tariff_bracket.json")
COPY = "Zz Qst Bracket 3633"
TABLE = f"tab{COPY}"


class TestTheBracketsOfATariffAreIndexed(FrappeTestCase):
	"""Played on an empty table made from the DocType's file: the real one holds millions of rows."""

	def setUp(self):
		with open(frappe.get_app_path("hrms", *DEFINITION)) as definition:
			doc = json.load(definition)
		doc.update(name=COPY, autoname="hash")
		self.meta = Meta(frappe.get_doc(doc))
		self.addCleanup(frappe.db.sql_ddl, f"DROP TABLE IF EXISTS `{TABLE}`")
		frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `{TABLE}`")
		MariaDBTable(COPY, self.meta).create()

	def sync(self):
		"""What a migrate does to the table of a DocType whose file changed."""
		table = MariaDBTable(COPY, self.meta)
		table.setup_table_columns()
		table.alter()

	def index(self):
		return frappe.db.get_column_index(TABLE, "parent_tariff")

	def test_a_new_site_finds_the_brackets_of_a_tariff_by_an_index(self):
		self.sync()
		self.assertTrue(self.index())
		plan = frappe.db.sql(
			f"EXPLAIN DELETE FROM `{TABLE}` WHERE parent_tariff = 'QST-VD-2026-SAL'", as_dict=True
		)[0]
		self.assertEqual(plan.possible_keys, self.index().Key_name)

	def test_the_next_sync_gives_it_back_to_a_site_that_lost_it(self):
		if self.index():
			frappe.db.sql_ddl(f"ALTER TABLE `{TABLE}` DROP INDEX `{self.index().Key_name}`")
		self.sync()
		self.assertTrue(self.index())

	def test_the_sync_keeps_the_one_an_earlier_patch_made(self):
		if self.index():
			frappe.db.sql_ddl(f"ALTER TABLE `{TABLE}` DROP INDEX `{self.index().Key_name}`")
		frappe.db.sql_ddl(f"ALTER TABLE `{TABLE}` ADD INDEX idx_parent_tariff (parent_tariff)")
		self.sync()
		self.assertEqual(self.index().Key_name, "idx_parent_tariff", "dropped, or made twice")
