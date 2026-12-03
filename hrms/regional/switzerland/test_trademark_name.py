# //// Neoffice — added file (no upstream equivalent)
# //// Swissdec is a registered trademark: only a certified vendor may use the name in what it shows
# //// (neoffice-maintenance#3755). This test keeps it off every text a user reads.
"""No screen of the app may show the name of the certification label.

Technical identifiers keep it: DocType names, field names, module paths, URLs. What a person reads
(labels, help texts, messages, workspace links, translations) must not carry it.
"""

import ast
import json
import re
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[2]

NAME = re.compile(r"swiss\s?dec", re.IGNORECASE)

# DocType names are identifiers in code, and every catalogue below gives them a neutral wording.
DOCTYPES = (
	"Swissdec Declaration Employee",
	"Swissdec Declaration",
	"Swissdec EMA Notification",
	"Swissdec Transmitter Settings",
)
LANGUAGES = ("fr", "de", "it", "en")

# SQL table names, URLs, desk addresses of the DocTypes and snake_case identifiers. No other hyphenated
# form is one: « Swissdec-certified » is a wording.
SLUGS = "|".join(name.lower().replace(" ", "-") for name in DOCTYPES)
IDENTIFIERS = re.compile(
	r"tab(?:" + "|".join(DOCTYPES) + r")"
	r"|https?://\S*"
	r"|urn:\S*"
	r"|[\w./-]*(?:swissdec_|[_.]swissdec|(?:" + SLUGS + r")(?![\w]))[\w./-]*",
	re.IGNORECASE,
)

SHOWN_KEYS = {
	"action_label",
	"card_name",
	"content",
	"description",
	"intro_text",
	"label",
	"message",
	"placeholder",
	"success_message",
	"title",
}

SKIPPED_DIRS = {"node_modules", "dist", "__pycache__", "locale", "gateway", "patches", "tests"}


def files(suffix):
	for path in sorted(APP.rglob(f"*{suffix}")):
		if SKIPPED_DIRS & set(path.relative_to(APP).parts):
			continue
		if path.name.startswith("test_") or path.stem.endswith(("_test", ".test", ".spec")):
			continue
		yield path


def says_the_name(text):
	if text.strip() in DOCTYPES:
		return False
	return bool(NAME.search(IDENTIFIERS.sub(" ", text)))


def shown_values(node):
	if isinstance(node, dict):
		for key, value in node.items():
			if isinstance(value, str):
				if key in SHOWN_KEYS or (key == "options" and node.get("fieldtype") == "Select"):
					yield key, value
			else:
				yield from shown_values(value)
	elif isinstance(node, list):
		for item in node:
			yield from shown_values(item)


def python_strings(source):
	tree = ast.parse(source)
	docstrings = set()
	for node in ast.walk(tree):
		if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
			first = node.body[0] if node.body else None
			if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
				docstrings.add(id(first.value))
	for node in ast.walk(tree):
		if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
			yield node.lineno, node.value


def js_strings(source):
	position, end = 0, len(source)
	while position < end:
		if source.startswith("//", position):
			found = source.find("\n", position)
			position = end if found < 0 else found
		elif source.startswith("/*", position):
			found = source.find("*/", position + 2)
			position = end if found < 0 else found + 2
		elif source[position] in "\"'`":
			quote, closing = source[position], position + 1
			while closing < end and source[closing] != quote:
				if source[closing] == "\n" and quote != "`":
					break
				closing += 2 if source[closing] == "\\" else 1
			yield source.count("\n", 0, position) + 1, source[position + 1 : closing]
			position = closing + 1
		else:
			position += 1


class TestTheNameIsNotShown(unittest.TestCase):
	def report(self, found):
		self.assertEqual(found, [], "\n" + "\n".join(found))

	def test_the_guard_tells_a_wording_from_an_identifier(self):
		for wording in ("Swissdec-certified", "Swissdec-zertifiziert", "the Swissdec model", "(Swissdec)"):
			self.assertTrue(says_the_name(wording), wording)
		for identifier in ("/app/swissdec-ema-notification", "swissdec_enabled", "Swissdec EMA Notification"):
			self.assertFalse(says_the_name(identifier), identifier)

	def test_json_labels_and_help_texts(self):
		found = []
		for path in files(".json"):
			try:
				document = json.loads(path.read_text(encoding="utf-8"))
			except (ValueError, UnicodeDecodeError):
				continue
			for key, value in shown_values(document):
				# a label equal to a DocType name is shown as is when no catalogue translates it
				if NAME.search(IDENTIFIERS.sub(" ", value)):
					found.append(f"{path.relative_to(APP)}: {key}: {value[:100]}")
		self.report(found)

	def test_python_messages(self):
		found = []
		for path in files(".py"):
			for line, value in python_strings(path.read_text(encoding="utf-8")):
				if says_the_name(value):
					found.append(f"{path.relative_to(APP)}:{line}: {value.strip()[:100]}")
		self.report(found)

	def test_javascript_messages(self):
		found = []
		for suffix in (".js", ".vue", ".ts"):
			for path in files(suffix):
				if "public" in path.parts and path.name.endswith(".min.js"):
					continue
				for line, value in js_strings(path.read_text(encoding="utf-8", errors="ignore")):
					if says_the_name(value):
						found.append(f"{path.relative_to(APP)}:{line}: {value.strip()[:100]}")
		self.report(found)

	def test_templates(self):
		found = []
		comments = re.compile(r"\{#.*?#\}|<!--.*?-->|/\*.*?\*/", re.DOTALL)
		for path in files(".html"):
			text = comments.sub(" ", path.read_text(encoding="utf-8", errors="ignore"))
			for number, line in enumerate(text.splitlines(), 1):
				if says_the_name(line):
					found.append(f"{path.relative_to(APP)}:{number}: {line.strip()[:100]}")
		self.report(found)

	def test_catalogues(self):
		from babel.messages.pofile import read_po

		found = []
		for language in LANGUAGES:
			path = APP / "locale" / f"{language}.po"
			if not path.exists():
				found.append(f"locale/{language}.po is missing")
				continue
			with path.open("rb") as handle:
				catalog = read_po(handle)
			for doctype in DOCTYPES:
				message = catalog.get(doctype)
				if not message or not message.string or message.fuzzy:
					found.append(f"{language}: no wording for the DocType name {doctype!r}")
			for message in catalog:
				strings = message.string if isinstance(message.string, tuple) else (message.string,)
				if message.id and any(says_the_name(s) or s.strip() in DOCTYPES for s in strings if s):
					found.append(f"{language}: {strings[0][:100]}")
		self.report(found)
