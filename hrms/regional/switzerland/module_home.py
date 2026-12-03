# //// Neoffice — added file (no upstream equivalent): where each step of the « Swiss Payroll » getting-started
# //// band leads. neoffice_theme draws that band from the Module Onboarding, but opens only the address an app
# //// gives for a step (hook `neoffice_module_home`): with none, every pill opened /app, which answers with the
# //// home page (neoffice-maintenance#3759).
"""The getting-started band of the Swiss Payroll space, as neoffice_theme draws it."""

import frappe
from frappe.desk.utils import slug

WORKSPACE = ONBOARDING = "Swiss Payroll"

# A step that is only read through is done once opened, as Frappe's own « Go to Page » does:
# {step: the doctype one needs to read}. Any other step is not ticked by opening it.
READ_THROUGH = {"Review Swiss Wage Types": "Swiss Wage Type"}


def config():
	"""The hook `neoffice_module_home`: what the theme needs to know about the space this app ships."""
	return {WORKSPACE: {"steps_meta": steps_meta}}


def steps_meta():
	"""{step: how the band opens it}, read on the Onboarding Steps, so a step added later has its address."""
	names = frappe.get_all(
		"Onboarding Step Map",
		filters={"parent": ONBOARDING, "parenttype": "Module Onboarding"},
		pluck="step",
	)
	steps = frappe.get_all(
		"Onboarding Step",
		filters={"name": ["in", names or [""]]},
		fields=["name", "action", "path", "reference_document", "is_complete"],
	)
	return {step.name: meta for step in steps if (meta := _meta(step))}


def _meta(step):
	if step.action == "Go to Page" and step.path:
		meta = {"route": step.path}
		if step.name in READ_THROUGH:
			meta.update(doctype=READ_THROUGH[step.name], perm="read", mark="open")
		return meta
	if step.action == "Create Entry" and step.reference_document:
		# as Frappe's widget: a new document while the step is to do, the list once it is done
		route = "/app/" + slug(step.reference_document)
		return {
			"route": route if step.is_complete else route + "/new",
			"doctype": step.reference_document,
			"perm": "create",
		}
	return None
