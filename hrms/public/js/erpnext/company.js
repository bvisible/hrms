// Copyright (c) 2022, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on("Company", {
	// //// Neoffice — a person of HR changes the HR fields of a company and nothing else (hrms.overrides.company_hr_fields): the
	// //// server names them, the others are drawn read-only from the first drawing of the form.
	onload: function (frm) {
		const own = frm.doc.__onload?.hr_fields;
		if (!own) return;
		for (const df of frappe.meta.get_docfields("Company", frm.docname)) {
			if (!own.includes(df.fieldname)) df.read_only = 1;
		}
	},

	refresh: function (frm) {
		// //// Neoffice — said on the form, with the reason the other fields are closed
		if (frm.doc.__onload?.hr_fields) {
			frm.set_intro(
				__(
					"You can change the HR and payroll tab of this company and its holiday list. The rest is for its administrators."
				)
			);
		}
		frm.set_query("default_expense_claim_payable_account", function () {
			return {
				filters: {
					company: frm.doc.name,
					is_group: 0,
				},
			};
		});

		frm.set_query("default_employee_advance_account", function () {
			return {
				filters: {
					company: frm.doc.name,
					is_group: 0,
					root_type: "Asset",
					account_type: "Receivable",
				},
			};
		});

		frm.set_query("default_payroll_payable_account", function () {
			return {
				filters: {
					company: frm.doc.name,
					is_group: 0,
					root_type: "Liability",
				},
			};
		});

		frm.set_query("hra_component", function () {
			return {
				filters: { type: "Earning" },
			};
		});
	},
});
