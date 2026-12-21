import frappe


def execute():
	# //// Neoffice — upstream 16 also deletes "HR" and "Expense Claims" here (it replaces them with one space per
	# //// module). Ours are kept: "HR" is our HR space, parent of Swiss Payroll, and "Expense Claims" sits under it
	# //// (hr/workspace/, patches/v15_0/add_swiss_payroll_workspace.py). Drop when our spaces move to upstream's.
	old_workspaces = ["Salary Payout", "Employee Lifecycle", "Overview", "Attendance"]

	for workspace in old_workspaces:
		if frappe.db.exists("Workspace", {"name": workspace, "public": 1, "for_user": ("is", "Not Set")}):
			frappe.delete_doc("Workspace", workspace, force=True)
		if sidebar := frappe.db.exists(
			"Workspace Sidebar", {"name": workspace, "for_user": ("is", "Not Set")}
		):
			frappe.delete_doc("Workspace Sidebar", sidebar)
		if icon := frappe.db.exists("Desktop Icon", {"link_type": "Workspace", "link_to": workspace}):
			frappe.delete_doc("Desktop Icon", icon)
