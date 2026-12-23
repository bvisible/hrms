# //// Neoffice — added file (no upstream equivalent): the address of a share link is the site being browsed's (R14).
"""A share link carries the address of the site being browsed, whatever the shop's app is.

It was asked of the old shop's app inside a catch-all: without that app a second site shared the main site's address, a wrong
link and no error. The app that resolves the site now answers, through the hook `site_url_provider`; with none, the instance's own.
"""

import unittest
from unittest.mock import patch

from hrms.hr.careers import share

PROVIDER = "some_app.site.site_url"


def second_site(path=""):
	return "https://second.example" + (f"/{path.lstrip('/')}" if path else "")


class TestTheAddressOfAShareLink(unittest.TestCase):
	def test_the_site_that_is_browsed_gives_its_address(self):
		with (
			patch("frappe.get_hooks", return_value=[PROVIDER]) as hooks,
			patch("frappe.get_attr", return_value=second_site) as get_attr,
			patch("frappe.utils.get_url", return_value="https://main.example"),
		):
			self.assertEqual(share.base_url(), "https://second.example")
			self.assertEqual(share.page_url("/jobs/accountant"), "https://second.example/jobs/accountant")
		hooks.assert_called_with("site_url_provider")
		get_attr.assert_called_with(PROVIDER)

	def test_without_a_provider_the_address_is_the_instances_own(self):
		with (
			patch("frappe.get_hooks", return_value=[]),
			patch("frappe.utils.get_url", return_value="https://main.example/"),
		):
			self.assertEqual(share.base_url(), "https://main.example")
			self.assertEqual(share.page_url("jobs/accountant"), "https://main.example/jobs/accountant")

	def test_the_old_shop_is_not_asked(self):
		with (
			patch.dict(
				"sys.modules", {"webshop": None, "webshop.webshop": None, "webshop.webshop.multi_site": None}
			),
			patch("frappe.get_hooks", return_value=[PROVIDER]),
			patch("frappe.get_attr", return_value=second_site),
		):
			self.assertEqual(share.base_url(), "https://second.example")
