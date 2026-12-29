# //// Neoffice — added file (no upstream equivalent): controller of the EMA notification — Swiss
# //// law requires arrival/change/departure to be announced independently of the yearly
# //// declaration.
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

import frappe
from frappe import _
from frappe.model.naming import append_number_if_name_exists
from frappe.utils import cint, now_datetime


class SwissdecEMANotification(frappe.model.document.Document):
	def autoname(self):
		"""Generate name: EMA-{abbr}-{employee}-{E|M|A}-{YYMMDD}, then -1, -2… when it is taken."""
		abbr = self.company_abbr or frappe.db.get_value("Company", self.company, "abbr")
		emp_id = (self.employee or "").replace(" ", "-")[:20]
		event_code = (self.event_type or "M")[0]  # E, M, or A
		# event_date may be a datetime.date (hook path) or a str (API path)
		date_str = str(self.event_date or "").replace("-", "")[2:]  # YYMMDD
		# Only 20 letters of the employee are kept: two people hired the same day whose names start alike, or a second
		# change of one person on the same day, asked for the same name. The second notice was then refused and lost
		# (ema_hooks only logs it), so a hire could go without being announced.
		self.name = append_number_if_name_exists(self.doctype, f"EMA-{abbr}-{emp_id}-{event_code}-{date_str}")

	def onload(self):
		# //// Neoffice — the form offers transmission only where the gateway is switched on, as the
		# //// declaration does (neoffice-maintenance#3755): read here, where HR staff need no right on the settings.
		self.set_onload(
			"transmission_enabled",
			cint(frappe.db.get_single_value("Swissdec Transmitter Settings", "enabled")),
		)

	def validate(self):
		self._snapshot_employee()

	def _snapshot_employee(self):
		"""Capture current employee state for the notification."""
		if not self.employee:
			return

		emp = frappe.get_cached_doc("Employee", self.employee)
		self.snapshot_marital_status = emp.get("marital_status") or ""
		self.snapshot_fiscal_canton = emp.get("ch_fiscal_canton") or ""
		self.snapshot_work_percentage = emp.get("ch_work_percentage") or 100
		self.snapshot_entry_date = emp.get("ch_entry_date") or emp.get("date_of_joining")
		self.snapshot_exit_date = emp.get("ch_exit_date") or emp.get("relieving_date")
		self.snapshot_permit_type = emp.get("ch_permit_type") or ""

	@frappe.whitelist()
	def populate_from_employee(self):
		"""Manually refresh snapshot from current employee data."""
		# //// Neoffice — write permission check added. frappe.handler.run_doc_method asserts read and
		# //// nothing else before calling a whitelisted document method, so this one was open to
		# //// any account holding read: it overwrites the employee snapshot and saves.
		self.check_permission("write")
		self._snapshot_employee()
		self.save()
		frappe.msgprint(_("Employee snapshot updated."), indicator="green")

	@frappe.whitelist()
	def export_xml(self):
		"""Generate and attach the EMA XML file."""
		# //// Neoffice — write permission check added. frappe.handler.run_doc_method asserts read and
		# //// nothing else before calling a whitelisted document method, so this one was open to
		# //// any account holding read: it attaches the EMA file (AVS number, permit, dates) and saves.
		self.check_permission("write")
		from hrms.regional.switzerland.swissdec_xml import generate_ema_notification
		from hrms.regional.switzerland.utils import get_swiss_social_insurance_config

		config = get_swiss_social_insurance_config(self.company)
		company_doc = frappe.get_cached_doc("Company", self.company)
		emp_doc = frappe.get_cached_doc("Employee", self.employee)

		institutions = {
			"notify_avs": self.notify_avs,
			"notify_fak": self.notify_fak,
			"notify_bvg": self.notify_bvg,
		}

		xml_bytes = generate_ema_notification(
			company_data=company_doc.as_dict(),
			employee_doc=emp_doc.as_dict(),
			event_type=self.event_type,
			event_date=self.event_date,
			institutions=institutions,
			config=config,
		)

		filename = f"EMA_{self.company_abbr}_{self.employee}_{self.event_type}.xml"

		# Remove old file if exists
		if self.xml_file:
			old_files = frappe.get_all(
				"File", filters={"file_url": self.xml_file, "attached_to_name": self.name}
			)
			for f in old_files:
				frappe.delete_doc("File", f.name, ignore_permissions=True)

		# //// Neoffice — attached to its field, or the save below attaches a second File to xml_file
		# //// (Frappe's attach_files_to_document), and the export shows twice among the attachments.
		file_doc = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": filename,
				"content": xml_bytes,
				"attached_to_doctype": self.doctype,
				"attached_to_name": self.name,
				"attached_to_field": "xml_file",
				"is_private": 1,
			}
		)
		file_doc.save(ignore_permissions=True)

		self.xml_file = file_doc.file_url
		self.exported_on = now_datetime()
		self.status = "Exported"
		self.save()

		frappe.msgprint(
			_("EMA XML exported: {0}").format(filename),
			indicator="green",
		)

	@frappe.whitelist()
	def transmit(self):
		"""Transmit the EMA notification via the Swissdec Gateway."""
		# //// Neoffice — write permission check added. frappe.handler.run_doc_method asserts read and
		# //// nothing else before calling a whitelisted document method, so this one was open to
		# //// any account holding read: it FILES the notification with the institutions and saves the transmission id.
		self.check_permission("write")
		from hrms.regional.switzerland.swissdec_transmitter import transmit_declaration

		if self.status != "Exported":
			frappe.throw(
				_("EMA must be in 'Exported' status to transmit. Current status: {0}").format(
					self.status
				)
			)

		result = transmit_declaration(self.name, doctype=self.doctype)

		self.transmission_id = result.get("transmission_id")
		self.transmitted_on = now_datetime()
		self.declaration_id = result.get("declaration_id")
		# //// Neoffice — response_message no longer mirrors response_status: the outcome word goes
		# //// in the Data field, the gateway's free-text reason in the Small Text field where it
		# //// fits instead of being truncated away.
		self.response_status = result.get("response_status")
		self.response_message = result.get("response_message")
		self.transmission_log = result.get("transmission_log")

		self.status = result.get("final_status", "Transmitted")
		self.save()

		if self.status == "Accepted":
			frappe.msgprint(
				_("EMA accepted. ID: {0}").format(self.declaration_id),
				indicator="green",
			)
		elif self.status == "Transmitted":
			frappe.msgprint(
				_("EMA sent. Awaiting response. TX ID: {0}").format(self.transmission_id),
				indicator="blue",
			)
		else:
			frappe.msgprint(
				# //// Neoffice — shows the reason: response_status is now the outcome word.
				_("EMA rejected: {0}").format(self.response_message or self.response_status),
				indicator="red",
			)

	@frappe.whitelist()
	def check_status(self):
		"""Check the status of a pending EMA transmission."""
		# //// Neoffice — write permission check added. frappe.handler.run_doc_method asserts read and
		# //// nothing else before calling a whitelisted document method, so this one was open to
		# //// any account holding read: it saves the status the gateway reports.
		self.check_permission("write")
		from hrms.regional.switzerland.swissdec_transmitter import check_transmission_status

		if self.status != "Transmitted":
			frappe.throw(
				_("Can only check status for 'Transmitted' notifications. Current: {0}").format(
					self.status
				)
			)

		result = check_transmission_status(self.name, doctype=self.doctype)

		new_status = result.get("status")
		if new_status in ("Accepted", "Rejected"):
			self.status = new_status
			# //// Neoffice — outcome in response_status, reason in response_message (see transmit).
			self.response_status = new_status
			self.response_message = result.get("message")
			if result.get("declaration_id"):
				self.declaration_id = result["declaration_id"]

			log_update = (
				f"\n\n--- Status Check: {now_datetime()} ---\n"
				f"Status: {new_status}\n"
				f"Message: {result.get('message', '')}\n"
			)
			self.transmission_log = (self.transmission_log or "") + log_update
			self.save()

			frappe.msgprint(
				_("Status updated to: {0}").format(new_status),
				indicator="green" if new_status == "Accepted" else "red",
			)
		else:
			frappe.msgprint(
				_("Still processing: {0}").format(result.get("message", "")),
				indicator="blue",
			)
