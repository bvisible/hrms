# //// Neoffice — added file (no upstream equivalent): the bulk import of the ESTV brackets gives every bracket its `name`.
# Copyright (c) 2026, Neoffice and contributors
# License: GNU General Public License v3. See license.txt

"""The bulk import of source-tax brackets works on every shape of the bracket table.

`Swiss QST Tariff Bracket` is an autoincrement doctype: Frappe 15 backs it with a MariaDB sequence and creates its `name`
with no default and no AUTO_INCREMENT. The raw INSERT of the import left `name` out, so on an instance born from the image
(30.11.2026) every batch died on error 1364 (« Field 'name' doesn't have a default value ») and the
instance kept 0 of the 26 cantons. The tests play the three shapes of the column against a fake database: they read the
text of the INSERT and the values it carries.
"""

import unittest
from unittest.mock import MagicMock, patch

import frappe

from hrms.regional.switzerland import estv_parser

BRACKET = {
	"canton": "ZH",
	"tariff_code": "A0N",
	"valid_from": None,
	"income_from": 0,
	"income_step": 100,
	"num_children": 0,
	"tax_amount": 0,
	"tax_rate": 0.25,
}
SEQUENCE = "nextval(`swiss_qst_tariff_bracket_id_seq`)"


class TestBulkImportGivesEveryBracketItsName(unittest.TestCase):
	def _import(self, column):
		"""Import two brackets with a `name` column of this shape (EXTRA, COLUMN_DEFAULT): (the INSERT, its values, the column reads)."""
		inserts, column_reads = [], []

		def sql(query, values=None, *args, **kwargs):
			if "information_schema.columns" in query:
				column_reads.append(query)
				return [column]
			inserts.append((query, values))

		database = MagicMock()
		database.sql.side_effect = sql
		with (
			patch.object(frappe, "db", database, create=True),
			patch.object(estv_parser, "ensure_bracket_lookup_index"),
			patch.object(frappe.utils, "now_datetime", return_value="2026-12-02 00:00:00"),
		):
			estv_parser.bulk_import_tariff_brackets("QST-ZH-2026-SAL", [dict(BRACKET), dict(BRACKET)], "SAL")
		self.assertEqual(len(inserts), 1)
		return inserts[0][0], inserts[0][1], column_reads

	def test_a_standard_frappe_table_gets_its_names_from_its_sequence(self):
		"""The shape of an instance born from the image: no AUTO_INCREMENT, no default: `name` comes from the sequence."""
		query, values, _ = self._import(("", None))
		self.assertIn("(name, parent_tariff,", query)
		self.assertEqual(query.count(SEQUENCE), 2, "one per row")
		self.assertEqual(query.count("%s"), len(values))
		self.assertEqual(len(values), 28)

	def test_a_table_with_auto_increment_is_left_to_fill_itself(self):
		"""The shape of the development instance, AUTO_INCREMENT put back by hand: a name given here would collide."""
		query, values, _ = self._import(("auto_increment", None))
		self.assertNotIn("name,", query.replace("parent_tariff", ""))
		self.assertNotIn("nextval", query)
		self.assertEqual(query.count("%s"), len(values))
		self.assertEqual(len(values), 28)

	def test_a_table_whose_name_has_a_default_is_left_to_fill_itself(self):
		"""A sequence set as the default of the column (set by hand to import on an instance of the standard shape)."""
		query, values, _ = self._import(("", "nextval(`_x`.`swiss_qst_tariff_bracket_id_seq`)"))
		self.assertNotIn("nextval", query)
		self.assertEqual(len(values), 28)

	def test_the_column_is_read_once_per_import_not_once_per_batch(self):
		brackets = [dict(BRACKET) for _ in range(12000)]  # three batches of 5000
		inserts, reads = [], []

		def sql(query, values=None, *args, **kwargs):
			(reads if "information_schema.columns" in query else inserts).append(query)
			return [("", None)] if "information_schema.columns" in query else None

		database = MagicMock()
		database.sql.side_effect = sql
		with (
			patch.object(frappe, "db", database, create=True),
			patch.object(estv_parser, "ensure_bracket_lookup_index"),
			patch.object(frappe.utils, "now_datetime", return_value="2026-12-02 00:00:00"),
		):
			estv_parser.bulk_import_tariff_brackets("QST-ZH-2026-SAL", brackets, "SAL")
		self.assertEqual(len(inserts), 3)
		self.assertEqual(len(reads), 1)


if __name__ == "__main__":
	unittest.main()
