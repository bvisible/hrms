# //// Neoffice — added file (no upstream equivalent)
"""The phone app says « yesterday » and « on 1 Dec » in the account's language (maintenance#3349).

`frontend/` has no test runner: the function is read from its source and played by node, with a clock that answers what
the test wants. No site is needed.
"""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "formatters.js"

PLAY = """
const French = {"{0} yesterday": "{0}, hier", "{0} on {1}": "{0}, le {1}"};
const translate = (text, values = []) => (French[text] ?? text).replace(/\\{(\\d)\\}/g, (_, at) => values[at]);
const formats = {LT: "08:15", "hh:mm a": "08:15 am", "D MMM": "1 déc.", "D MMM, YYYY": "1 déc., 2025"};
const at = {format: (wanted) => formats[wanted], isToday: () => day === "today", isYesterday: () => day === "yesterday",
	isSame: () => day === "this year"};
const provided = {dayjs: () => at, createDocumentResource: () => ({}), __: translate};
let day;
__SOURCE__
console.log(JSON.stringify(["today", "yesterday", "this year", "before"].map((said) => {
	day = said;
	return formatTimestamp("2026-12-01 08:15:00");
})));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestThePhoneTranslatesTheWordsAroundATime(unittest.TestCase):
	def test_no_english_word_is_left_around_a_time(self):
		source = SOURCE.read_text(encoding="utf-8").replace("export const", "const")
		# What the file imports is given by the script above; a name it forgets to import stays unknown, as in the app.
		source = re.sub(r"^import \{?\s*(\w+)\s*\}? from .*$", r"const \1 = provided.\1", source, flags=re.M)
		played = subprocess.run(
			["node", "--input-type=module", "-e", PLAY.replace("__SOURCE__", source)],
			capture_output=True,
			text=True,
			check=True,
			timeout=60,
		)
		self.assertEqual(
			json.loads(played.stdout), ["08:15", "08:15, hier", "08:15, le 1 déc.", "08:15, le 1 déc., 2025"]
		)
