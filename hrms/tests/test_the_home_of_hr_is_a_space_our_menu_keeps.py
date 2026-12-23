# //// Neoffice — added file (no upstream equivalent)
"""The way back to HR opens a page that exists on a site of ours.

Frappe 16 sends the application's tile and the roster's « Frappe HR » link to /desk/hr-setup, the home of one of its own
sidebars. Our menu replaces those sidebars and the theme removes their workspaces at every migrate, so the link opened
« not found » (23.12.2026). Reads files only.
"""

import json
import re
import unittest
from pathlib import Path

from frappe.utils import slug

from hrms import hooks

APP = Path(hooks.__file__).parent


def _workspaces():
	"""{address: name} of the workspaces this application ships."""
	names = (json.loads(path.read_text())["name"] for path in APP.glob("*/workspace/*/*.json"))
	return {slug(name): name for name in names}


class TestTheHomeOfHR(unittest.TestCase):
	def test_it_is_a_workspace_the_theme_keeps(self):
		name = _workspaces().get(hooks.app_home.removeprefix("/desk/"))
		self.assertTrue(name, f"{hooks.app_home} opens no workspace of this application")
		try:
			from neoffice_theme.migrations.cleanup_workspaces import EXPECTED_REMOVALS
		except ImportError:
			return
		self.assertNotIn(name, EXPECTED_REMOVALS)

	def test_the_roster_goes_back_to_it(self):
		source = (APP.parent / "roster/src/components/NavBar.vue").read_text()
		self.assertEqual(re.findall(r'<a href="(/desk/[^"]*)"', source), [hooks.app_home])


if __name__ == "__main__":
	unittest.main()
