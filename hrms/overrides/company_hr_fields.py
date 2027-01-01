# //// Neoffice — added file (no upstream equivalent): on a company, a person of HR changes the fields of HR, and nothing else.
# Copyright (c) 2027, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt
"""What the role HR Manager may change on a Company.

Frappe 15 gave that role no right on a company. ERPNext 16 gives it « write » (its commit 534891aac4) for the payroll fields,
and a right of Frappe is on the whole record: its name, its logo, its bank and default accounts, the day the books are
frozen until. Whoever holds the right through HR Manager alone now changes the tab « HR & Payroll » and the holiday list.

The question Frappe asks before any write, « may this person change this company? », is answered no by default. Every method
that asks it before it writes by itself (the logo, the phone number and the e-mail of a printed document, a renaming) is
closed with it, those of other apps and those to come included. The answer is yes for one thing: a record being saved whose
changes, if it has any, are all fields of HR. A screen of HR that writes by itself asks `check_may_write` instead; a door that
asks before it takes the values asks again about the record as it would leave it (Nora's `update_document`).
"""

import frappe
from frappe import _
from frappe.model import display_fieldtypes, table_fields
from frappe.permissions import push_perm_check_log
from frappe.utils import cint, cstr, flt, get_datetime, getdate

HR_ROLE = "HR Manager"
HR_TAB = "hr_and_payroll_tab"
# Shown among the details of the company, chosen by HR: the payroll setup and the company's holidays write it too.
HR_FIELDS_ELSEWHERE = ("default_holiday_list",)


def hr_fields() -> set[str]:
	"""The fields of the tab « HR & Payroll » as this site has them, and the holiday list."""
	fields, inside = set(HR_FIELDS_ELSEWHERE), False
	for df in frappe.get_meta("Company").fields:
		if df.fieldtype == "Tab Break":
			inside = df.fieldname == HR_TAB
		elif inside and df.fieldtype not in display_fieldtypes:
			fields.add(df.fieldname)
	return fields


def writes_hr_fields_only(user: str | None = None) -> bool:
	"""Whether `user` holds the right to change a company through HR Manager and no other role."""
	user = user or frappe.session.user
	if user == "Administrator":
		return False
	writers = {row.role for row in frappe.get_meta("Company").permissions if row.write and not row.permlevel}
	return writers & set(frappe.get_roles(user)) == {HR_ROLE}


def has_permission(doc, ptype=None, user=None, debug=False) -> bool:
	"""The permission hook of Company."""
	if ptype != "write" or not writes_hr_fields_only(user) or doc.is_new():
		return True
	changed = changed_fields(doc)
	refused = sorted(changed - hr_fields())
	if refused:
		push_perm_check_log(
			_(
				"HR changes the HR and payroll fields of a company. This one is for its administrators: {0}"
			).format(", ".join(_(doc.meta.get_label(fieldname)) for fieldname in refused)),
			debug=debug,
		)
		return False
	# Saved as it stands, or with the value it already has, a company is no refusal. Anywhere else an unchanged record is a
	# method asking before it writes by itself.
	return bool(changed) or _is_being_saved(doc)


def _is_being_saved(doc) -> bool:
	"""Document._save settles this flag before it asks whether the person may write, and nothing else of Frappe does: a record
	read to be asked about, or to be renamed, has none."""
	return doc.flags.ignore_version is not None


def may_write(company: str, user: str | None = None) -> bool:
	"""Whether `user` may change the HR fields of `company`: whoever may change the company, and a person of HR who reads it."""
	if frappe.has_permission("Company", "write", doc=company, user=user):
		return True
	# the right itself as Frappe gives it to the person, which the hook above narrows
	held = frappe.permissions.get_role_permissions("Company", user=user).get("write")
	return (
		bool(held)
		and writes_hr_fields_only(user)
		and bool(frappe.has_permission("Company", "read", doc=company, user=user))
	)


def check_may_write(company: str) -> None:
	"""For a screen of HR that writes the company's HR fields by itself."""
	if not may_write(company):
		frappe.has_permission("Company", "write", doc=company, throw=True)


def tell_the_form(doc, method=None) -> None:
	"""The form shows the other fields read-only to a person of HR (public/js/erpnext/company.js)."""
	if writes_hr_fields_only():
		doc.set_onload("hr_fields", sorted(hr_fields()))


def changed_fields(doc) -> set[str]:
	"""The fields of `doc` that differ from the record in the database, its tables included."""
	stored = frappe.get_doc(doc.doctype, doc.name)
	return {
		df.fieldname
		for df in doc.meta.fields
		if (df.fieldtype in table_fields or df.fieldtype not in display_fieldtypes)
		and not df.get("is_virtual")
		and _value(df, doc) != _value(df, stored)
	}


def _value(df, doc):
	"""A field's value as the database keeps it: a form sends « 1 », « 2027-01-01 » and null for 1, a date and an empty text."""
	value = doc.get(df.fieldname)
	if df.fieldtype in table_fields:
		columns = [
			column
			for column in frappe.get_meta(df.options).fields
			if column.fieldtype not in display_fieldtypes and not column.get("is_virtual")
		]
		return [[_value(column, row) for column in columns] for row in value or []]
	if df.fieldtype in ("Check", "Int"):
		return cint(value)
	if df.fieldtype in ("Float", "Currency", "Percent"):
		return flt(value, 9)
	if df.fieldtype == "Date":
		return getdate(value) if value else None
	if df.fieldtype == "Datetime":
		return get_datetime(value) if value else None
	return cstr(value)
