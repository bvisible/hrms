# //// Neoffice — added file (no upstream equivalent): unit tests of the send of a Swissdec declaration through the
# //// certified payroll in the background (swissdec_declaration.py, _send_through_relay and its job).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""The send checks who can go at once, then runs as a job whose outcome comes back to the form. No hub, no queue.

python -m unittest hrms.regional.switzerland.test_relay_send
"""

import types
import unittest
from unittest import mock

import frappe

from hrms.payroll.doctype.swissdec_declaration import swissdec_declaration as module
from hrms.regional.switzerland import odoo_relay

Declaration = module.SwissdecDeclaration
READY = {"blocked": [], "people": 3, "manual": odoo_relay.MANUAL_DECLARATION}
BLOCKED = {
	"blocked": [{"employee": "EMP-1", "employee_name": "A Person", "code": "avs", "reason": "No AVS number"}],
	"people": 2,
	"manual": odoo_relay.MANUAL_DECLARATION,
}


def declaration(status="Validated"):
	doc = types.SimpleNamespace(
		name="SDD-TEST-2026-M04",
		status=status,
		company="Test Company",
		fiscal_year="2026",
		declaration_type="Monthly",
		declaration_month=4,
	)
	doc._check_relay_status = lambda: Declaration._check_relay_status(doc)
	return doc


class _Case(unittest.TestCase):
	def setUp(self):
		self.enqueue = mock.MagicMock()
		self.enqueued = mock.MagicMock(return_value=False)
		self.check = mock.MagicMock(return_value=dict(READY))
		for patcher in (
			mock.patch.object(module, "_", lambda text: text),
			mock.patch.object(module.frappe, "throw", self._throw),
			mock.patch.object(module.frappe, "enqueue", self.enqueue),
			mock.patch.object(
				module.frappe,
				"get_cached_doc",
				return_value=frappe._dict(year_start_date=frappe.utils.getdate("2026-01-01")),
			),
			mock.patch.object(module.frappe, "session", frappe._dict(user="payroll@example.com")),
			mock.patch("frappe.utils.background_jobs.is_job_enqueued", self.enqueued),
			mock.patch.object(odoo_relay, "check_before_sending", self.check),
		):
			patcher.start()
			self.addCleanup(patcher.stop)

	@staticmethod
	def _throw(message, exc=Exception):
		raise exc(message)


class TestTheSendStartsInTheBackground(_Case):
	"""07.12.2026: the certified payroll takes about 3.5 s a person and a month; a company of 37 people took it more than
	the 120 s a request may last, and the send was cut off half-way."""

	def test_when_everybody_can_go_the_send_is_queued_once_per_declaration(self):
		answer = Declaration._send_through_relay(declaration(), 1)
		self.assertEqual(answer, {"queued": True})
		kwargs = self.enqueue.call_args.kwargs
		self.assertIs(self.enqueue.call_args.args[0], module.send_through_relay_in_background)
		self.assertEqual(kwargs["queue"], "long")
		self.assertEqual(kwargs["job_id"], module.RELAY_JOB + "SDD-TEST-2026-M04")
		self.assertTrue(kwargs["deduplicate"])
		self.assertGreaterEqual(kwargs["timeout"], 37 * 12 * 3.5)
		self.assertEqual(
			(kwargs["declaration"], kwargs["test"], kwargs["requested_by"]),
			("SDD-TEST-2026-M04", 1, "payroll@example.com"),
		)
		self.check.assert_called_once_with("Test Company", 2026, "Monthly", 4)

	def test_the_job_is_told_the_language_of_the_request(self):
		with mock.patch.object(module.frappe.local, "lang", "fr"):
			Declaration._send_through_relay(declaration(), 1)
		self.assertEqual(self.enqueue.call_args.kwargs["lang"], "fr")

	def test_who_cannot_go_is_said_at_once_and_nothing_is_queued(self):
		self.check.return_value = dict(BLOCKED)
		answer = Declaration._send_through_relay(declaration(), 1)
		self.assertIs(answer["sent"], False)
		self.assertEqual(answer["blocked"][0]["employee"], "EMP-1")
		self.enqueue.assert_not_called()

	def test_a_declaration_being_sent_is_not_sent_twice(self):
		self.enqueued.return_value = True
		with self.assertRaises(Exception) as refused:
			Declaration._send_through_relay(declaration(), 1)
		self.assertIn("already being sent", str(refused.exception))
		self.enqueue.assert_not_called()

	def test_a_draft_is_not_sent(self):
		with self.assertRaises(Exception):
			Declaration._send_through_relay(declaration(status="Draft"), 1)
		self.enqueue.assert_not_called()


class TestTheJobBringsTheOutcomeBack(unittest.TestCase):
	def run_job(self, outcome, lang="fr"):
		doc = mock.MagicMock()
		self.spoken = []

		def transmit(test):
			self.spoken.append(frappe.local.lang)
			if isinstance(outcome, Exception):
				raise outcome
			return outcome

		doc._transmit_through_relay.side_effect = transmit
		with (
			mock.patch.object(module.frappe.local, "lang", "en"),
			mock.patch("frappe.translate.get_user_lang", return_value="de"),
			mock.patch.object(module, "_", lambda text: text),
			mock.patch.object(module.frappe, "get_doc", return_value=doc),
			mock.patch.object(module.frappe, "db") as db,
			mock.patch.object(module.frappe, "publish_realtime") as publish,
			mock.patch.object(module.frappe, "log_error") as log_error,
			mock.patch.object(module.frappe, "get_traceback", return_value="traceback"),
		):
			module.send_through_relay_in_background("SDD-TEST-2026-M04", 1, "payroll@example.com", lang)
		event, payload = publish.call_args.args
		self.assertEqual(event, module.RELAY_DONE_EVENT)
		self.assertEqual(publish.call_args.kwargs["user"], "payroll@example.com")
		self.assertEqual(payload["declaration"], "SDD-TEST-2026-M04")
		note = doc.add_comment.call_args.args[1]
		return payload, note, db, log_error

	def test_a_send_says_what_left_and_leaves_it_in_the_timeline(self):
		payload, note, db, _log = self.run_job(
			{
				"sent": True,
				"message": "Sent (test).<br>The source tax of 04/2026 did not leave",
				"indicator": "orange",
			}
		)
		self.assertIs(payload["sent"], True)
		self.assertEqual(payload["indicator"], "orange")
		self.assertIn("The source tax of 04/2026 did not leave", note)
		db.commit.assert_called_once()

	def test_people_the_certified_payroll_refused_come_back_as_the_list_of_before_the_send(self):
		payload, note, _db, _log = self.run_job({"sent": False, **BLOCKED})
		self.assertIs(payload["sent"], False)
		self.assertNotIn("error", payload)
		self.assertEqual(payload["blocked"][0]["employee"], "EMP-1")
		self.assertIn("1", note)

	def test_an_error_is_said_logged_and_leaves_nothing_half_done(self):
		payload, note, db, log_error = self.run_job(RuntimeError("hub unreachable"))
		self.assertIs(payload["error"], True)
		self.assertEqual(payload["indicator"], "red")
		self.assertIn("hub unreachable", payload["message"])
		self.assertIn("hub unreachable", note)
		db.rollback.assert_called_once()
		log_error.assert_called_once()

	def test_a_refusal_of_ours_is_said_without_a_log(self):
		payload, _note, _db, log_error = self.run_job(frappe.ValidationError("No submitted salary slip"))
		self.assertIn("No submitted salary slip", payload["message"])
		log_error.assert_not_called()

	def test_the_job_speaks_the_language_of_the_request(self):
		"""07.12.2026: a job runs in the site's language; the outcome came back to a French screen in English."""
		self.run_job({"sent": True, "message": "Sent", "indicator": "green"}, lang="fr")
		self.assertEqual(self.spoken, ["fr"])

	def test_without_the_language_of_the_request_the_job_speaks_that_of_whoever_asked(self):
		self.run_job({"sent": True, "message": "Sent", "indicator": "green"}, lang=None)
		self.assertEqual(self.spoken, ["de"])
