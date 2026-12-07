# //// Neoffice — added file (no upstream equivalent): Employee on_update hook detecting the changes
# //// that must be announced to the insurers (EMA). Wired in hooks.py doc_events.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""EMA (Eintritt/Mutation/Austritt) change detection hooks for Employee."""

import frappe
from frappe.utils import today

# Fields that trigger an EMA Mutation notification when changed
EMA_TRACKED_FIELDS = (
	"marital_status",
	"ch_fiscal_canton",
	"ch_work_percentage",
	"ch_permit_type",
	"ch_avs_number",
	"ch_nationality",
)


def detect_ema_changes(doc, method=None):
	"""Detect EMA-relevant changes on Employee and create draft notifications.

	Called via doc_events Employee.on_update hook. Only triggers for
	companies with country_code == "Switzerland" or a Swiss Social
	Insurance Config.

	Args:
		doc: Employee document being saved.
		method: Hook method name (unused).
	"""
	# //// Neoffice — a record made by the « every desk account is an employee » catch-up (neoffice_theme.users) is an
	# //// anchor for people already in post, not a hire: it must not drop a draft « Eintritt ». Made in the same save
	# //// by that code only; remove it together with that catch-up (vault note Neoffice/03-DevOps/269).
	if doc.flags.get("neo_account_employee"):
		return

	# //// Neoffice — an agency temp worker on the sites (Employee.neoconstruction_staffing, a field of neoconstruction)
	# //// works in a crew but is employed and declared by his agency: the company files no EMA for him, neither
	# //// Eintritt, Mutation nor Austritt. A trainee is the company's own hire and keeps them. Remove with that field.
	if doc.get("neoconstruction_staffing") == "Agency temp worker":
		return

	# //// Neoffice — an offer of Neoffice that closes payroll (Neoffice Go for the salons, `go_salon`) keeps the Employee
	# //// as the anchor of the planning and of « who did the service », not as a hire the company declares through
	# //// Neoffice. A draft written then would wait unseen until payroll opens, and could be sent as a false entry. The
	# //// theme's offer gate says whether the offer closes these notifications; without an offer (every dedicated
	# //// server) or without the theme, the hook works as before (neoffice-maintenance#3946).
	if _offer_closes_the_notifications():
		return

	if not _is_swiss_company(doc.company):
		return

	# Detect event type
	previous = doc.get_doc_before_save()

	if not previous:
		# New employee — Eintritt
		_create_ema_notification(doc, "Eintritt", "New employee created.")
		return

	# Austritt: status changed to "Left" or exit date set
	if _is_austritt(doc, previous):
		exit_date = doc.get("ch_exit_date") or doc.get("relieving_date") or today()
		_create_ema_notification(
			doc, "Austritt", "Employee status changed to Left.", event_date=exit_date
		)
		return

	# Mutation: check tracked fields
	changes = _detect_field_changes(doc, previous)
	if changes:
		details = "; ".join(
			f"{field}: {old_val} → {new_val}" for field, old_val, new_val in changes
		)
		_create_ema_notification(doc, "Mutation", details)


# //// Neoffice — added function (no upstream equivalent): asks the Neoffice theme whether the site's offer closes the
# //// EMA notifications (offer_gate.is_closed_doctype: closed with their module, Payroll, unless the offer keeps them
# //// by name). Imported inside the function, as erpnext's is_generic_item does: hrms never needs the theme, and a site
# //// without it answers « no » and behaves as upstream. Remove together with the theme's offers.
def _offer_closes_the_notifications():
	try:
		from neoffice_theme.offer_gate import is_closed_doctype
	except ImportError:
		return False
	return is_closed_doctype("Swissdec EMA Notification")


def _is_swiss_company(company):
	"""Check if the company has a Swiss Social Insurance Config."""
	if not company:
		return False
	return frappe.db.exists(
		"Swiss Social Insurance Config", {"company": company}
	)


def _is_austritt(doc, previous):
	"""Check if the employee is leaving."""
	# Status changed to Left
	if doc.status == "Left" and previous.status != "Left":
		return True
	# Exit date was set (and wasn't before)
	new_exit = doc.get("ch_exit_date") or doc.get("relieving_date")
	old_exit = previous.get("ch_exit_date") or previous.get("relieving_date")
	if new_exit and not old_exit:
		return True
	return False


def _detect_field_changes(doc, previous):
	"""Compare EMA-tracked fields between current and previous state.

	Returns:
		list of (field_name, old_value, new_value) tuples for changed fields.
	"""
	changes = []
	for field in EMA_TRACKED_FIELDS:
		old_val = previous.get(field)
		new_val = doc.get(field)
		if str(old_val or "") != str(new_val or ""):
			changes.append((field, old_val, new_val))
	return changes


def _create_ema_notification(doc, event_type, change_details, event_date=None):
	"""Create a draft EMA notification for the employee.

	Args:
		doc: Employee document.
		event_type: "Eintritt", "Mutation", or "Austritt".
		change_details: Description of what changed.
		event_date: Optional event date (defaults to today).
	"""
	if event_date is None:
		if event_type == "Eintritt":
			event_date = doc.get("ch_entry_date") or doc.get("date_of_joining") or today()
		else:
			event_date = today()

	# One draft per employee/type/day: the deterministic autoname collides
	# on a second same-day event. Append to the existing draft instead of
	# failing the insert with a DuplicateEntryError.
	existing = frappe.db.exists(
		"Swissdec EMA Notification",
		{
			"employee": doc.name,
			"event_type": event_type,
			"event_date": event_date,
			"status": "Draft",
		},
	)
	if existing:
		current = frappe.db.get_value("Swissdec EMA Notification", existing, "change_details") or ""
		if change_details not in current:
			frappe.db.set_value(
				"Swissdec EMA Notification",
				existing,
				"change_details",
				(current + "\n" + change_details).strip(),
			)
		return

	try:
		ema = frappe.get_doc(
			{
				"doctype": "Swissdec EMA Notification",
				"company": doc.company,
				"employee": doc.name,
				"event_type": event_type,
				"event_date": event_date,
				"change_details": change_details,
			}
		)
		ema.insert(ignore_permissions=True)
		# //// Neoffice — the event is stored as « Eintritt » / « Mutation » / « Austritt »: the reader gets its
		# //// translation, as on the form, never the stored value (neoffice-maintenance#3759).
		frappe.msgprint(
			frappe._("EMA notification ({0}) created for {1}.").format(
				frappe._(event_type), doc.employee_name
			),
			indicator="blue",
			alert=True,
		)
	except Exception:
		# Don't block employee save if EMA creation fails
		frappe.log_error("EMA creation failed", frappe.get_traceback())
