from email_reply_parser import EmailReplyParser

import frappe
from frappe import _  # //// Neoffice — for the message of the right check of get_data


@frappe.whitelist()
def get_data(start=0):
	# //// Neoffice — rights are checked on the page: its own roles decide. Upstream's v16
	# //// line no longer has the method: goes with this branch.
	if not frappe.get_cached_doc("Page", "team-updates").is_permitted():
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	# frappe.only_for('Employee', 'System Manager')
	data = frappe.get_all(
		"Communication",
		fields=("content", "text_content", "sender", "creation"),
		filters=dict(reference_doctype="Daily Work Summary"),
		order_by="creation desc",
		limit=40,
		start=start,
	)

	for d in data:
		d.sender_name = frappe.db.get_value("Employee", {"user_id": d.sender}, "employee_name") or d.sender
		if d.text_content:
			d.content = frappe.utils.md_to_html(EmailReplyParser.parse_reply(d.text_content))

	return data
