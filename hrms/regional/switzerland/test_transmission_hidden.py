# //// Neoffice — added file (no upstream equivalent): while Neoffice transmits no salary declaration,
# //// transmission is offered nowhere (neoffice-maintenance#3755).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import json
from pathlib import Path

import frappe
from frappe.tests.roles import as_role
from frappe.tests.utils import FrappeTestCase

APP = Path(__file__).resolve().parents[2]
SETTINGS = "Swissdec Transmitter Settings"
MANAGER = "lt-transmission-hr@yopmail.com"


class TestTransmissionIsNotOffered(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		frappe.db.savepoint("transmission_hidden")
		self.addCleanup(frappe.db.rollback, save_point="transmission_hidden")
		if not frappe.db.exists("User", MANAGER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": MANAGER,
					"first_name": "lt-transmission-hr",
					"send_welcome_email": 0,
					"roles": [{"role": "HR Manager"}, {"role": "HR User"}],
				}
			).insert(ignore_permissions=True)
		frappe.db.set_single_value(SETTINGS, "enabled", 0)

	def notification(self):
		company = frappe.db.get_value("Company", {}, "name")
		# not erpnext's make_employee: it names records a site may not hold (a gender in English)
		employee = frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": "lt-transmission-employee",
				"company": company,
				"gender": frappe.db.get_value("Gender", {}, "name"),
				"date_of_birth": "1990-01-01",
				"date_of_joining": "2026-01-01",
			}
		).insert().name
		with as_role(MANAGER):
			doc = frappe.get_doc(
				{
					"doctype": "Swissdec EMA Notification",
					"company": company,
					"employee": employee,
					"event_type": "Mutation",
					"event_date": "2026-01-31",
				}
			).insert()
		doc.db_set("status", "Exported")
		return doc.name

	def test_the_form_says_whether_a_gateway_is_switched_on(self):
		name = self.notification()
		for enabled in (0, 1):
			frappe.db.set_single_value(SETTINGS, "enabled", enabled)
			with as_role(MANAGER):
				doc = frappe.get_doc("Swissdec EMA Notification", name)
				doc.run_method("onload")
				self.assertEqual(doc.get_onload("transmission_enabled"), enabled)

	def test_hr_cannot_transmit_while_it_is_off(self):
		name = self.notification()
		with as_role(MANAGER):
			doc = frappe.get_doc("Swissdec EMA Notification", name)
			with self.assertRaisesRegex(frappe.ValidationError, "does not transmit"):
				doc.transmit()
		self.assertEqual(frappe.db.get_value(doc.doctype, name, "status"), "Exported")

	def test_no_workspace_leads_to_the_transmitter_settings(self):
		# the files, not the database: what a migrate writes on every instance
		for workspace in ("payroll", "swiss_payroll"):
			path = APP / "payroll" / "workspace" / workspace / f"{workspace}.json"
			document = json.loads(path.read_text(encoding="utf-8"))
			targets = [row.get("link_to") for key in ("links", "shortcuts") for row in document.get(key, [])]
			self.assertIn("Swissdec Declaration", targets, workspace)
			self.assertNotIn(SETTINGS, targets, workspace)

	def test_the_export_switch_and_its_version_are_hidden(self):
		name = "swiss_social_insurance_config"
		path = APP / "payroll" / "doctype" / name / f"{name}.json"
		fields = {f["fieldname"]: f for f in json.loads(path.read_text(encoding="utf-8"))["fields"]}
		for fieldname in ("swissdec_enabled", "elm_version"):
			self.assertEqual(fields[fieldname].get("hidden"), 1, fieldname)
