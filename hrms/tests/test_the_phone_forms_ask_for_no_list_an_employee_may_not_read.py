# //// Neoffice — added file (no upstream equivalent)
"""What the phone app asks as an employee opens an expense claim or an advance (neoffice-maintenance#3360).

Each opening made four to six refused searches, and a refusal was said three times.
"""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

import frappe
import frappe.client
from frappe.desk.search import search_link
from frappe.permissions import add_permission, setup_custom_perms
from frappe.tests.utils import FrappeTestCase
from frappe.utils import today

from erpnext.setup.doctype.employee.test_employee import make_employee

import hrms.api

FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "src"
PERSON = "phone-forms-person@example.com"
FORMS = (
	"Expense Claim",
	"Expense Claim Detail",
	"Expense Taxes and Charges",
	"Employee Advance",
	"Leave Application",
	"Shift Request",
	"Attendance Request",
)

# What frappe-ui 0.1.105 does with a refused request: frappeRequest calls onError as it reads the answer, then as it passes
# the error on (utils/request.js, utils/frappeRequest.js); createResource calls it as well (resources/resources.js).
REFUSED = """
let said = 0;
const frappeRequest = async (options) => {
	options.onError && options.onError();
	options.onError && options.onError();
	throw new Error("refused");
};
__SOURCE__
const options = {url: "frappe.client.insert", onError: () => said++};
try { await __FETCHER__({...options, params: {}}) } catch { options.onError() }
console.log(said);
"""


class TestThePhoneFormsAskForNoListAnEmployeeMayNotRead(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(frappe.set_user, "Administrator")
		# what make_employee writes on a person, on a site set up in another language than English
		for doctype, field, name in (
			("Gender", "gender", "Female"),
			("Employment Type", "employee_type_name", "Intern"),
		):
			if not frappe.db.exists(doctype, name):
				frappe.get_doc({"doctype": doctype, field: name}).insert(ignore_permissions=True)
		self.employee = make_employee(PERSON, company="_Test Company", create_user_permission=1)
		frappe.db.delete("Salary Structure Assignment", {"employee": self.employee})

	def test_a_field_says_its_list_is_closed_exactly_when_its_search_is_refused(self):
		frappe.set_user(PERSON)
		closed = set()
		for form in FORMS:
			for field in hrms.api.get_doctype_fields(form):
				if field.get("fieldtype") != "Link":
					continue
				with self.subTest(form=form, field=field.get("fieldname")):
					if field.get("list_closed"):
						closed.add((form, field.get("fieldname")))
						self.assertRaises(frappe.PermissionError, search_link, field.get("options"), "")
					else:
						search_link(field.get("options"), "")
		# the searches of the issue that ERPNext itself closes to an employee. The others (cost center, project, department)
		# are the choice of each site: next test.
		for name in (
			("Expense Claim", "payable_account"),
			("Expense Claim", "mode_of_payment"),
			("Expense Taxes and Charges", "account_head"),
		):
			self.assertIn(name, closed)
		self.assertNotIn(("Expense Claim Detail", "expense_type"), closed)

	def test_a_list_opens_and_closes_with_the_right_the_site_gives(self):
		# ERPNext lets an employee pick a cost center, and a site takes that right back: the form says what is in force
		frappe.db.savepoint("rights_on_cost_centers")
		self.addCleanup(frappe.clear_cache, doctype="Cost Center")
		self.addCleanup(frappe.db.rollback, save_point="rights_on_cost_centers")
		setup_custom_perms("Cost Center")
		frappe.db.delete("Custom DocPerm", {"parent": "Cost Center", "role": "Employee"})
		for given in (False, True):
			with self.subTest(given=given):
				frappe.set_user("Administrator")
				if given:
					add_permission("Cost Center", "Employee", ptype="select")
				frappe.clear_cache(doctype="Cost Center")
				frappe.set_user(PERSON)
				field = next(
					f
					for f in hrms.api.get_doctype_fields("Expense Claim")
					if f.get("fieldname") == "cost_center"
				)
				self.assertEqual(bool(field.get("list_closed")), not given)
				if given:
					search_link("Cost Center", "")
				else:
					self.assertRaises(frappe.PermissionError, search_link, "Cost Center", "")

	def test_nothing_is_closed_to_who_reads_everything(self):
		for form in FORMS:
			self.assertFalse(
				[f.get("fieldname") for f in hrms.api.get_doctype_fields(form) if f.get("list_closed")]
			)

	# //// Neoffice (16) — the form of version-16 takes the currency from the employee's own record, else from the company
	# //// (views/employee_advance/Form.vue): the method version-15 asks, get_advance_currency, has no caller here and no test.
	def test_an_advance_is_saved_without_a_salary_structure(self):
		frappe.set_user(PERSON)
		asked = frappe.client.get_value("Employee", ["salary_currency"], {"name": self.employee})
		currency = asked.get("salary_currency") or hrms.api.get_company_currencies()["_Test Company"][0]
		# what views/employee_advance/Form.vue sends
		advance = frappe.client.insert(
			{
				"doctype": "Employee Advance",
				"employee": self.employee,
				"company": "_Test Company",
				"posting_date": today(),
				"currency": currency,
				"purpose": "Train tickets",
				"advance_amount": 100,
			}
		)
		saved = frappe.get_doc("Employee Advance", advance.name)
		self.assertEqual((saved.currency, saved.owner, saved.advance_amount), (currency, PERSON, 100))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestARefusalIsSaidOnce(unittest.TestCase):
	def test_the_app_says_a_refused_save_once(self):
		main = (FRONTEND / "main.js").read_text(encoding="utf-8")
		fetcher = main.split('setConfig("resourceFetcher", ')[1].split(")")[0]
		file = FRONTEND / "utils" / f"{fetcher}.js"
		source = file.read_text(encoding="utf-8") if file.exists() else ""
		source = "\n".join(line for line in source.splitlines() if not line.startswith("import ")).replace(
			"export const", "const"
		)
		played = subprocess.run(
			[
				"node",
				"--input-type=module",
				"-e",
				REFUSED.replace("__SOURCE__", source).replace("__FETCHER__", fetcher),
			],
			capture_output=True,
			text=True,
			check=True,
			timeout=60,
		)
		self.assertEqual(json.loads(played.stdout), 1)
