import frappe
from frappe import _  # //// Neoffice — for the message of the right check of get_children
from frappe.query_builder.functions import Count


# //// Neoffice — the parameters are typed, as in upstream's v16 line.
@frappe.whitelist()
def get_children(parent: str | None = None, company: str | None = None, exclude_node: str | None = None):
	# //// Neoffice — rights are checked on the page: its own roles decide, as in upstream's v16 line. Goes with this branch.
	if (
		frappe.get_cached_value("User", frappe.session.user, "user_type") != "System User"
		or not frappe.get_cached_doc("Page", "organizational-chart").is_permitted()
	):
		frappe.throw(_("You do not have access to the Organizational Chart"), frappe.PermissionError)
	filters = [["status", "=", "Active"]]
	if company and company != "All Companies":
		filters.append(["company", "=", company])

	if parent and company and parent != company:
		filters.append(["reports_to", "=", parent])
	else:
		filters.append(["reports_to", "=", ""])

	if exclude_node:
		filters.append(["name", "!=", exclude_node])

	employees = frappe.get_all(
		"Employee",
		fields=[
			"employee_name as name",
			"name as id",
			"lft",
			"rgt",
			"reports_to",
			"image",
			"designation as title",
		],
		filters=filters,
		order_by="name",
	)

	for employee in employees:
		employee.connections = get_connections(employee.id, employee.lft, employee.rgt)
		employee.expandable = bool(employee.connections)

	return employees


def get_connections(employee: str, lft: int, rgt: int) -> int:
	Employee = frappe.qb.DocType("Employee")
	query = (
		frappe.qb.from_(Employee)
		.select(Count(Employee.name))
		.where((Employee.lft > lft) & (Employee.rgt < rgt) & (Employee.status == "Active"))
	).run()

	return query[0][0]
