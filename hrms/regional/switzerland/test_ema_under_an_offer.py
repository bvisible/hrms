# //// Neoffice — added file (no upstream equivalent): an offer of Neoffice that closes payroll (Neoffice Go for the
# //// salons, `go_salon`) leaves no EMA draft behind a new employee; without an offer, under an offer that keeps payroll,
# //// or without the Neoffice theme, the draft is written as before (ema_hooks._offer_closes_the_notifications,
# //// neoffice-maintenance#3946).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import sys
import unittest
from contextlib import contextmanager
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import today

PREFIX = "Ema Offer Test "
# The key the hub writes in a site's config, and the offers of the theme's gate (neoffice_theme/offer_gate.py)
OFFER_KEY = "neoffice_offer"
SALONS_OFFER = "go_salon"
AN_OFFER_THAT_KEEPS_PAYROLL = "zz_test_keeps_payroll"


def _theme_gate():
	try:
		from neoffice_theme import offer_gate
	except ImportError:
		return None
	return offer_gate


def _forget():
	"""The gate reads an offer's scope once per request (frappe.local): each case starts afresh."""
	for offer in (SALONS_OFFER, AN_OFFER_THAT_KEEPS_PAYROLL, "None"):
		attr = f"neo_offer_scope_{offer}"
		if getattr(frappe.local, attr, None) is not None:
			delattr(frappe.local, attr)


@contextmanager
def _without_the_theme():
	"""Importing the gate fails, as on a bench without the theme (None in sys.modules halts the import); only that
	entry is put back, so that nothing imported meanwhile is dropped."""
	name = "neoffice_theme.offer_gate"
	saved = sys.modules.get(name)
	sys.modules[name] = None
	try:
		yield
	finally:
		if saved is None:
			sys.modules.pop(name, None)
		else:
			sys.modules[name] = saved


def _drafts(employee):
	return frappe.get_all(
		"Swissdec EMA Notification", filters={"employee": employee}, pluck="event_type", order_by="creation"
	)


class TestEmaUnderAnOffer(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.db.get_value(
			"Company", {}, "name"
		)

	def setUp(self):
		super().setUp()
		_forget()
		self.addCleanup(_forget)
		# a company of the test site stands for a Swiss one (as the other EMA tests do)
		swiss = patch("hrms.regional.switzerland.ema_hooks._is_swiss_company", return_value=True)
		swiss.start()
		self.addCleanup(swiss.stop)

	def tearDown(self):
		for name in frappe.get_all("Employee", filters={"first_name": ["like", f"{PREFIX}%"]}, pluck="name"):
			frappe.db.delete("Swissdec EMA Notification", {"employee": name})
			frappe.delete_doc("Employee", name, force=1, ignore_permissions=True)
		super().tearDown()

	def _hire(self, tag):
		"""A new employee, as the salon's team or HR makes one: the save runs the Employee hooks (on_update)."""
		doc = frappe.new_doc("Employee")
		doc.update(
			{
				"naming_series": (doc.meta.get_field("naming_series").options or "").split("\n")[0]
				or "HR-EMP-",
				"first_name": f"{PREFIX}{tag}",
				"last_name": "Hire",
				"company": self.company,
				"status": "Active",
				"gender": frappe.get_all("Gender", pluck="name", limit=1)[0],
				"date_of_birth": "1994-09-02",
				"date_of_joining": today(),
			}
		)
		doc.flags.ignore_mandatory = True
		doc.flags.ignore_permissions = True
		doc.insert()
		return doc.name

	def _offer(self, offer):
		return patch.dict(frappe.local.conf, {OFFER_KEY: offer})

	def test_under_the_salons_offer_a_new_employee_leaves_no_draft(self):
		if not _theme_gate():
			self.skipTest("the Neoffice theme is not installed: no offer closes anything")
		with self._offer(SALONS_OFFER):
			self.assertTrue(_theme_gate().is_closed_doctype("Swissdec EMA Notification"))
			employee = self._hire("salon")
		self.assertEqual(_drafts(employee), [])

	def test_without_an_offer_the_draft_is_written_as_before(self):
		with patch.dict(frappe.local.conf, {}):
			frappe.local.conf.pop(OFFER_KEY, None)
			employee = self._hire("dedicated")
		self.assertEqual(_drafts(employee), ["Eintritt"])

	def test_under_an_offer_that_keeps_payroll_the_draft_is_written(self):
		gate = _theme_gate()
		if not gate:
			self.skipTest("the Neoffice theme is not installed: no offer exists")
		# an offer that closes the website only: payroll stays open
		with (
			patch.dict(gate.OFFERS, {AN_OFFER_THAT_KEEPS_PAYROLL: ("website",)}),
			self._offer(AN_OFFER_THAT_KEEPS_PAYROLL),
		):
			self.assertEqual(gate.current_offer(), AN_OFFER_THAT_KEEPS_PAYROLL)
			self.assertFalse(gate.is_closed_doctype("Swissdec EMA Notification"))
			employee = self._hire("keeps payroll")
		self.assertEqual(_drafts(employee), ["Eintritt"])

	def test_without_the_theme_the_salons_offer_changes_nothing(self):
		# a bench where the theme's code is not there: hrms works as upstream, whatever the site config says
		with _without_the_theme(), self._offer(SALONS_OFFER):
			employee = self._hire("no theme")
		self.assertEqual(_drafts(employee), ["Eintritt"])


if __name__ == "__main__":
	unittest.main()
