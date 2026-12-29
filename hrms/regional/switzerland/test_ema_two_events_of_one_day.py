# //// Neoffice — added file (no upstream equivalent): no EMA notice is lost because another one has its name. The name keeps
# //// 20 letters of the employee: two people hired the same day whose names start alike asked for the same one, the second
# //// notice was refused and only the error log knew (found 29.12.2026, 121 lines in the log of our own site).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import unittest
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import today

from hrms.regional.switzerland import ema_hooks

NOTICE = "Swissdec EMA Notification"
# the first 20 letters are the same for the two of them
PEOPLE = ("Zz-Ema-Meme-Debut-De-Nom Anna", "Zz-Ema-Meme-Debut-De-Nom Bruno")


class TestEmaTwoEventsOfOneDay(FrappeTestCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(frappe.db.rollback)  # each test makes the same people
		self.company = frappe.db.get_single_value(
			"Global Defaults", "default_company"
		) or frappe.db.get_value("Company", {}, "name")
		self.failures = []
		log = patch.object(
			frappe, "log_error", side_effect=lambda *args, **kwargs: self.failures.append(args)
		)
		log.start()
		self.addCleanup(log.stop)

	def _person(self, name):
		"""An employee as the hook receives it, its name the one a site that names by the person gives."""
		employee = frappe.new_doc("Employee")
		employee.update(
			{
				"first_name": name,
				"employee_name": name,
				"company": self.company,
				"status": "Active",
				"gender": frappe.get_all("Gender", pluck="name", limit=1)[0],
				"date_of_birth": "1994-09-02",
				"date_of_joining": today(),
			}
		)
		employee.name = name
		employee.flags.name_set = True
		employee.flags.ignore_mandatory = True
		employee.flags.neo_account_employee = True  # the hook is called by the test, not by the save
		with patch.object(type(employee), "autoname", lambda self: None, create=True):
			employee.insert(ignore_permissions=True)
		return employee

	def _notices(self, employee, event_type):
		return frappe.get_all(NOTICE, {"employee": employee.name, "event_type": event_type}, pluck="name")

	def test_two_people_hired_the_same_day_are_both_announced(self):
		people = [self._person(name) for name in PEOPLE]
		self.assertEqual(len({person.name[:20] for person in people}), 1)
		for person in people:
			ema_hooks._create_ema_notification(person, "Eintritt", "New employee created.")
		names = [self._notices(person, "Eintritt") for person in people]
		self.assertEqual([len(found) for found in names], [1, 1])
		self.assertEqual(names[1], [names[0][0] + "-1"])
		self.assertEqual(self.failures, [])

	def test_a_second_change_the_day_the_first_was_exported_is_announced_too(self):
		person = self._person(PEOPLE[0])
		ema_hooks._create_ema_notification(person, "Mutation", "ch_permit_type: B → C")
		[first] = self._notices(person, "Mutation")
		frappe.db.set_value(NOTICE, first, "status", "Exported")
		ema_hooks._create_ema_notification(person, "Mutation", "marital_status: Single → Married")
		self.assertEqual(sorted(self._notices(person, "Mutation")), [first, first + "-1"])
		self.assertEqual(self.failures, [])

	def test_a_change_the_day_a_draft_waits_is_added_to_it(self):
		person = self._person(PEOPLE[0])
		ema_hooks._create_ema_notification(person, "Mutation", "ch_permit_type: B → C")
		ema_hooks._create_ema_notification(person, "Mutation", "marital_status: Single → Married")
		[only] = self._notices(person, "Mutation")
		details = frappe.db.get_value(NOTICE, only, "change_details")
		self.assertIn("ch_permit_type", details)
		self.assertIn("marital_status", details)


if __name__ == "__main__":
	unittest.main()
