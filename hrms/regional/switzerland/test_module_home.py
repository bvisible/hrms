# //// Neoffice — added file (no upstream equivalent): every step of the « Swiss Payroll » getting-started band
# //// has an address of its own, and the message of a new EMA notification says the event in the reader's words
# //// (neoffice-maintenance#3759).

from unittest.mock import MagicMock, patch

import frappe
from frappe.desk.utils import slug
from frappe.tests.utils import FrappeTestCase

from hrms.regional.switzerland import ema_hooks, module_home


class TestSwissPayrollBand(FrappeTestCase):
	def steps(self):
		names = [row.step for row in frappe.get_doc("Module Onboarding", module_home.ONBOARDING).steps]
		self.assertTrue(names)
		return names

	def test_the_theme_is_given_the_space(self):
		self.assertIn(
			"hrms.regional.switzerland.module_home.config", frappe.get_hooks("neoffice_module_home")
		)
		self.assertIs(module_home.config()[module_home.WORKSPACE]["steps_meta"], module_home.steps_meta)

	def test_every_step_opens_a_page_or_a_doctype_that_exists(self):
		meta = module_home.steps_meta()
		known = {slug(name) for name in frappe.get_all("DocType", pluck="name")}
		known.update(frappe.get_all("Page", pluck="name"))
		for step in self.steps():
			route = (meta.get(step) or {}).get("route") or ""
			self.assertTrue(route.startswith("/app/"), f"{step}: {route!r}")
			self.assertIn(route.split("/")[2], known, f"{step}: {route!r}")
			self.assertNotEqual(route.split("/")[2], "home", step)

	def test_reviewing_the_wage_types_opens_the_catalogue_and_ticks_the_step(self):
		review = module_home.steps_meta()["Review Swiss Wage Types"]
		self.assertEqual(review["route"], "/app/swiss-wage-type")
		self.assertEqual(
			(review["doctype"], review["perm"], review["mark"]), ("Swiss Wage Type", "read", "open")
		)

	def test_a_step_that_creates_opens_the_list_once_done(self):
		step = frappe._dict(
			name="x", action="Create Entry", path=None, reference_document="Salary Structure", is_complete=0
		)
		self.assertEqual(module_home._meta(step)["route"], "/app/salary-structure/new")
		step.is_complete = 1
		self.assertEqual(module_home._meta(step)["route"], "/app/salary-structure")


class TestEMANotificationMessage(FrappeTestCase):
	def test_the_message_says_the_translated_event(self):
		doc = frappe._dict(name="E2E-EMA", company="_Test Company", employee_name="Anna Muster")
		frappe.clear_messages()
		with (
			patch.object(ema_hooks.frappe, "_", lambda text, *a, **k: {"Eintritt": "Entrée"}.get(text, text)),
			patch.object(ema_hooks.frappe.db, "exists", return_value=None),
			patch.object(ema_hooks.frappe, "get_doc", return_value=MagicMock()),
		):
			ema_hooks._create_ema_notification(
				doc, "Eintritt", "New employee created.", event_date="2026-01-01"
			)
		said = " ".join(str(message.get("message")) for message in frappe.get_message_log())
		frappe.clear_messages()
		self.assertIn("(Entrée)", said)
		self.assertNotIn("Eintritt", said)
