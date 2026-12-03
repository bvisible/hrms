# //// Neoffice — added file (no upstream equivalent): the gateway client decides whether a Swissdec
# //// declaration was accepted. Reading "unsuccessful" as a success files a rejected declaration as
# //// Accepted, and nobody ever resends it — so the wording of the answer is pinned here.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import unittest
from unittest import mock

from hrms.regional.switzerland.swissdec_transmitter import (
	_text_reports_success,
	call_gateway,
	parse_tx_result,
	strip_tool_banner,
)


class TestTextReportsSuccess(unittest.TestCase):
	"""SwissDecTX also answers in plain text; "unsuccessful" contains "successful"."""

	def test_plain_success(self):
		self.assertTrue(_text_reports_success("Transmission Successful"))

	def test_unsuccessful_is_not_a_success(self):
		self.assertFalse(_text_reports_success("Transmission was unsuccessful"))

	def test_not_successful_is_not_a_success(self):
		self.assertFalse(_text_reports_success("The transmission was not successful"))

	def test_error_wins_over_success(self):
		self.assertFalse(_text_reports_success("Sent successfully, but 3 errors were reported"))

	def test_rejected(self):
		self.assertFalse(_text_reports_success("Declaration rejected by the receiver"))

	def test_empty(self):
		self.assertFalse(_text_reports_success(""))

	def test_unrelated_text_is_not_a_success(self):
		self.assertFalse(_text_reports_success("Processing, please wait"))


class TestParseTxResultOnNonXml(unittest.TestCase):
	"""The same wording, through the function the doctypes actually call."""

	def test_unsuccessful_plain_text_is_not_accepted(self):
		result = parse_tx_result("SwissDecTX: transmission unsuccessful (code 12)")
		self.assertFalse(result["success"])

	def test_successful_plain_text_is_accepted(self):
		result = parse_tx_result("SwissDecTX: transmission successful")
		self.assertTrue(result["success"])

	def test_no_result_is_not_accepted(self):
		result = parse_tx_result("")
		self.assertFalse(result["success"])
		self.assertEqual(result["status_message"], "No result XML received")


BANNER = (
	"SwissDecTX Transmitter Command-Line Interface - Version 5.09 (64-bit)\n"
	"Copyright (c) 2026 A Vendor. All Rights Reserved.\n"
	"\n"
)


class TestTheToolBannerIsNotKept(unittest.TestCase):
	"""What the gateway sends back is shown on the declaration: not the tool's own banner."""

	def test_the_banner_is_dropped_and_the_answer_stays(self):
		self.assertEqual(
			strip_tool_banner(BANNER + "Sending declaration data... \n\nSuccessful."),
			"Sending declaration data... \n\nSuccessful.",
		)

	def test_the_name_is_replaced_elsewhere(self):
		self.assertEqual(
			strip_tool_banner("SwissDecTX: transmission unsuccessful (code 12)"),
			"transmitter: transmission unsuccessful (code 12)",
		)

	def test_nothing_to_clean(self):
		self.assertEqual(
			strip_tool_banner("Copyright of the employer\nAccepted"), "Copyright of the employer\nAccepted"
		)
		self.assertEqual(strip_tool_banner(""), "")
		self.assertIsNone(strip_tool_banner(None))

	def test_a_plain_text_result_does_not_report_the_banner_as_its_status(self):
		result = parse_tx_result(BANNER + "Receiver unreachable")
		self.assertEqual(result["status_message"], "Receiver unreachable")

	def test_the_gateway_answer_is_cleaned_before_anyone_reads_it(self):
		answer = mock.Mock(status_code=200)
		answer.json.return_value = {
			"tx_id": "abc",
			"exit_code": 0,
			"output": BANNER + "Successful.",
			"error": BANNER + "SwissDecTX returned a warning",
		}
		settings = {"gateway_url": "https://gateway.invalid", "api_key": "k", "verify_tls": True}
		with (
			mock.patch(
				"hrms.regional.switzerland.swissdec_transmitter.get_transmitter_settings",
				return_value=settings,
			),
			mock.patch("requests.post", return_value=answer),
		):
			payload = call_gateway("/api/v1/transmit", method="POST")
		self.assertEqual(payload["output"], "Successful.")
		self.assertEqual(payload["error"], "transmitter returned a warning")
		self.assertEqual(payload["tx_id"], "abc")


if __name__ == "__main__":
	unittest.main()
