//// Neoffice — added file (no upstream equivalent): hiring goes through the wizard (the person, the
//// job, the permit and tax situation, the badge), not the full Employee form — « c'est très
//// compliqué de créer un employé » (2026-09-24). It opened only where the Swiss payroll runs; since
//// 29.12.2026 it opens everywhere, for whoever the page is open to: without the payroll, « New » gave a
//// window of six fields and never spoke of the account. The form stays one click away: /app/employee/new.
frappe.listview_settings["Employee"] = frappe.listview_settings["Employee"] || {};
(function (settings) {
	const onload = settings.onload;
	settings.onload = function (listview) {
		onload && onload(listview);
		if (!(frappe.boot.page_info || {})["swiss-employee-wizard"]) return;
		// The list's own "Add" button and its keyboard shortcut both call make_new_doc.
		listview.make_new_doc = () => frappe.set_route("swiss-employee-wizard");
	};
})(frappe.listview_settings["Employee"]);
