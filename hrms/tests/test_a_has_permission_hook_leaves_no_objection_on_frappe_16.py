# //// Neoffice — added file (no upstream equivalent): the has_permission hooks of the working time and of the Swiss salary certificate
# //// answer « no objection » on Frappe 16.
"""A `has_permission` hook of this app only refuses; what it does not refuse it leaves to the roles.

Frappe 15 takes a None for « nothing to say » and asks the next hook. Frappe 16 takes every falsy value for a refusal, None included, and
asks the next hook on True: the hooks of the working time statements and closings and of the Swiss salary certificates kept answering
None for the staff whose roles decide, and an account that was not Administrator was refused every one of those documents (20.12.2026).
Nothing is written, no model is called.
"""

import ast
import inspect
import unittest
from unittest.mock import patch

import frappe

from hrms.has_permission_answer import no_objection
from hrms.hr.working_time import closing, statement
from hrms.payroll.doctype.swiss_salary_certificate import swiss_salary_certificate as certificate

STAFF = "hr.manager@example.com"
EMPLOYEE_USER = "employee@example.com"


def engine(version):
	"""The Frappe the hook believes it runs on, for the length of one `with`."""
	return patch.object(frappe, "__version__", version)


class TestAHasPermissionHookLeavesNoObjectionOnFrappe16(unittest.TestCase):
	def test_the_answer_is_true_on_frappe_16_and_none_before(self):
		with engine("16.67.1"):
			self.assertIs(no_objection(), True)
		with engine("15.124.0"):
			self.assertIsNone(no_objection())

	def test_a_statement_for_the_staff_is_left_to_the_roles(self):
		doc = frappe._dict(doctype=statement.STATEMENT_DOCTYPE, employee="EMP-1", docstatus=1)
		with patch.object(statement, "_is_staff", return_value=True):
			with engine("16.67.1"):
				self.assertIs(statement.has_permission(doc, "read", user=STAFF), True)
			with engine("15.124.0"):
				self.assertIsNone(statement.has_permission(doc, "read", user=STAFF))

	def test_a_closing_for_the_staff_is_left_to_the_roles(self):
		doc = frappe._dict(doctype=closing.CLOSING_DOCTYPE, employee="EMP-1", docstatus=1)
		with patch.object(closing, "_is_staff", return_value=True):
			with engine("16.67.1"):
				self.assertIs(closing.has_permission(doc, "read", user=STAFF), True)
			with engine("15.124.0"):
				self.assertIsNone(closing.has_permission(doc, "read", user=STAFF))

	def test_a_certificate_for_the_payroll_staff_is_left_to_the_roles(self):
		doc = frappe._dict(doctype="Swiss Salary Certificate", employee="EMP-1", docstatus=1)
		with patch.object(certificate, "_is_payroll_staff", return_value=True):
			with engine("16.67.1"):
				self.assertIs(certificate.has_permission(doc, "read", user=STAFF), True)
			with engine("15.124.0"):
				self.assertIsNone(certificate.has_permission(doc, "read", user=STAFF))

	def test_an_employee_keeps_only_their_own_documents_on_both_engines(self):
		own = frappe._dict(doctype=statement.STATEMENT_DOCTYPE, employee="EMP-1", docstatus=1)
		colleague = frappe._dict(doctype=statement.STATEMENT_DOCTYPE, employee="EMP-2", docstatus=1)
		for module, name in (
			(statement, "_is_staff"),
			(closing, "_is_staff"),
			(certificate, "_is_payroll_staff"),
		):
			with (
				patch.object(module, name, return_value=False),
				patch.object(module, "_employees_of", return_value=["EMP-1"]),
			):
				for version in ("16.67.1", "15.124.0"):
					with engine(version):
						self.assertIs(
							module.has_permission(own, "read", user=EMPLOYEE_USER),
							True,
							(module.__name__, version),
						)
						self.assertIs(
							module.has_permission(colleague, "read", user=EMPLOYEE_USER),
							False,
							(module.__name__, version),
						)

	def test_no_hook_of_these_modules_can_answer_a_bare_none(self):
		for module in (statement, closing, certificate):
			tree = ast.parse(inspect.getsource(module))
			hook = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "has_permission")
			for node in ast.walk(hook):
				if isinstance(node, ast.Return):
					bare = node.value is None or (
						isinstance(node.value, ast.Constant) and node.value.value is None
					)
					self.assertFalse(
						bare, f"{module.__name__}.has_permission answers None at line {node.lineno}"
					)
			self.assertIsInstance(
				hook.body[-1], ast.Return, f"{module.__name__}.has_permission can fall through to None"
			)
