# //// Neoffice — added file (no upstream equivalent)
# Copyright (c) 2027, Neoffice and contributors
# See license.txt
"""Touching a notification in the phone app marks it as read. The app wrote it with frappe.client.set_value, which
asks for the right to write a PWA Notification: nobody has it, so the server refused and the red dot stayed."""

import frappe
from frappe.client import set_value as client_set_value

from erpnext.setup.doctype.employee.test_employee import make_employee

from hrms.api import get_unread_notifications_count
from hrms.tests.utils import HRMSTestSuite

METHOD = "hrms.api.mark_notification_as_read"
EMPLOYEE = "test_notification_touched@example.com"
COLLEAGUE = "test_notification_colleague@example.com"
HR = "test_notification_hr@example.com"


class TestANotificationTouchedOnThePhoneIsRead(HRMSTestSuite):
	def setUp(self):
		for user in (EMPLOYEE, COLLEAGUE, HR):
			make_employee(user, company="_Test Company")
		frappe.get_doc("User", HR).add_roles("HR Manager", "HR User")
		self.touched, self.untouched = notify(EMPLOYEE), notify(EMPLOYEE)
		self.of_hr = notify(HR)

	def test_the_one_they_touch_is_read_and_no_other(self):
		with self.set_user(EMPLOYEE):
			unread = get_unread_notifications_count()
			frappe.call(METHOD, name=self.touched)
			self.assertEqual(get_unread_notifications_count(), unread - 1)
		self.assertEqual(self.read(self.touched), 1)
		self.assertEqual(self.read(self.untouched), 0)

	def test_nobody_marks_the_notification_of_somebody_else(self):
		for user in (COLLEAGUE, HR):
			with self.subTest(user=user), self.set_user(user):
				frappe.call(METHOD, name=self.touched)
				self.assertEqual(self.read(self.touched), 0)
		with self.set_user(EMPLOYEE):
			frappe.call(METHOD, name=self.of_hr)
		self.assertEqual(self.read(self.of_hr), 0)

	def test_a_filter_in_place_of_the_name_is_refused(self):
		with self.set_user(COLLEAGUE):
			for name in (["!=", ""], {"to_user": EMPLOYEE}):
				self.assertRaises(frappe.FrappeTypeError, frappe.call, METHOD, name=name)
		self.assertEqual(self.read(self.touched), 0)

	def test_it_is_a_post_and_asks_for_an_account(self):
		method = frappe.get_attr(METHOD)
		self.assertEqual(list(frappe.allowed_http_methods_for_whitelisted_func[method]), ["POST"])
		with self.set_user("Guest"):
			self.assertRaises(frappe.PermissionError, frappe.is_whitelisted, method)

	def test_the_notification_itself_stays_closed_to_writing(self):
		with self.set_user(EMPLOYEE):
			self.assertRaises(
				frappe.PermissionError,
				client_set_value,
				"PWA Notification",
				self.touched,
				{"message": "Something else"},
			)

	def read(self, name):
		return frappe.db.get_value("PWA Notification", name, "read")


def notify(user):
	return (
		frappe.get_doc(
			{
				"doctype": "PWA Notification",
				"from_user": "Administrator",
				"to_user": user,
				"message": "Your Leave Application has been Approved",
				"reference_document_type": "Leave Application",
				"reference_document_name": "HR-LAP-0000-00000",
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
