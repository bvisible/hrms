//// Neoffice — added file (no upstream equivalent): desk form of the Swissdec declaration
//// (generate the ELM XML — an internal preview, Neoffice transmits nothing —,
//// transmit where a gateway is switched on, follow the status).
// Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
// License: GNU General Public License v3. See license.txt

frappe.ui.form.on("Swissdec Declaration", {
	setup(frm) {
		// Filter original_declaration to show only Accepted declarations
		// for the same company and fiscal year
		frm.set_query("original_declaration", () => {
			return {
				filters: {
					company: frm.doc.company,
					fiscal_year: frm.doc.fiscal_year,
					status: "Accepted",
					declaration_type: ["!=", "Correction"],
				},
			};
		});
	},

	refresh(frm) {
		// //// Neoffice — Neoffice does not transmit salary declarations (#3755): the XML
		// made here is an internal preview, and the gateway buttons show only where the gateway is
		// switched on (neoffice-maintenance#653).
		const certified_relay = !!(frm.doc.__onload && frm.doc.__onload.certified_relay);
		if (certified_relay) follow_relay_send(frm);
		//// Neoffice — every action below changes the declaration and its method asks for write: someone who may only read
		//// it is not offered them (an HR user saw « Send through the certified payroll », then a refusal; 07.12.2026).
		const can_write = !!frm.has_perm("write");
		const transmits =
			!!(frm.doc.__onload && frm.doc.__onload.transmission_enabled) || certified_relay;
		const can_transmit = can_write && transmits;
		// The intro says what the instance does, whoever reads it.
		if (!transmits && !frm.is_new()) {
			frm.set_intro(
				__(
					"Neoffice does not transmit salary declarations: you file them yourself. The XML made here is an internal preview, not a valid ELM declaration: do not send it."
				),
				"orange"
			);
		}

		// Populate Employees button
		if (can_write && frm.doc.company && frm.doc.fiscal_year && frm.doc.status === "Draft") {
			frm.add_custom_button(
				__("Populate Employees"),
				() => {
					frm.call("populate_employees").then(() => frm.refresh_fields());
				},
				__("Actions")
			);
		}

		// Validate button
		if (
			can_write &&
			frm.doc.employees &&
			frm.doc.employees.length > 0 &&
			frm.doc.status === "Draft"
		) {
			frm.add_custom_button(
				__("Validate"),
				() => {
					frm.call("run_validation").then(() => frm.refresh_fields());
				},
				__("Actions")
			);
		}

		// Internal XML preview button
		if (can_write && (frm.doc.status === "Validated" || frm.doc.status === "Exported")) {
			frm.add_custom_button(
				__("Internal XML preview"),
				() => {
					frm.call("export_xml").then(() => frm.refresh_fields());
				},
				__("Actions")
			);
		}

		// Transmit button
		if (can_transmit && frm.doc.status === "Exported" && !certified_relay) {
			frm.add_custom_button(
				__("Transmit"),
				() => {
					frappe.confirm(
						__("Are you sure you want to transmit this declaration?"),
						() => {
							frm.call("transmit").then(() => frm.refresh_fields());
						}
					);
				},
				__("Actions")
			);
		}

		//// Neoffice — through the certified payroll the hub relays to: no XML of ours, so from "Validated" on,
		//// and a test send unless the box is unticked (the hub refuses a real one it has not allowed).
		if (can_write && certified_relay && ["Validated", "Exported"].includes(frm.doc.status)) {
			frm.add_custom_button(
				__("Send through the certified payroll"),
				() => send_through_relay(frm, "transmit"),
				__("Actions")
			);
		}

		// Check Status button
		if (can_transmit && frm.doc.status === "Transmitted") {
			frm.add_custom_button(
				__("Check Status"),
				() => {
					frm.call("check_status").then(() => frm.refresh_fields());
				},
				__("Actions")
			);
		}

		// Import BVG Response button (for Accepted BVG-Projection)
		if (
			can_write &&
			frm.doc.declaration_type === "BVG-Projection" &&
			frm.doc.status === "Accepted"
		) {
			frm.add_custom_button(
				__("Import BVG Response"),
				() => {
					frappe.prompt(
						{
							fieldname: "csv_data",
							fieldtype: "Small Text",
							label: __("Paste CSV (employee,contribution)"),
							reqd: 1,
						},
						(values) => {
							// Parse CSV into contributions array
							let contributions = [];
							let lines = values.csv_data.trim().split("\n");
							for (let line of lines) {
								let parts = line.split(",");
								if (parts.length >= 2) {
									contributions.push({
										employee: parts[0].trim(),
										bvg_response_contribution: parseFloat(parts[1].trim()) || 0,
									});
								}
							}
							frm.call("import_bvg_response", {
								contributions: JSON.stringify(contributions),
							}).then(() => frm.refresh_fields());
						},
						__("Import BVG Contributions"),
						__("Import")
					);
				},
				__("Actions")
			);
		}

		// Re-transmit button
		if (can_transmit && frm.doc.status === "Rejected") {
			frm.add_custom_button(
				__("Re-transmit"),
				() => {
					//// Neoffice — through the certified payroll, the same window and outcome as the first send
					//// (it used to wipe the declaration and say nothing, 07.12.2026).
					if (certified_relay) {
						send_through_relay(frm, "retransmit");
						return;
					}
					frappe.confirm(
						__("Are you sure you want to re-transmit this rejected declaration?"),
						() => {
							frm.call("retransmit").then(() => frm.refresh_fields());
						}
					);
				},
				__("Actions")
			);
		}

		// Status indicator
		if (frm.doc.status) {
			const indicator_map = {
				Draft: "red",
				Validated: "blue",
				Exported: "orange",
				Transmitted: "yellow",
				Accepted: "green",
				Rejected: "red",
			};
			frm.page.set_indicator(__(frm.doc.status), indicator_map[frm.doc.status] || "grey");
		}
	},
});

//// Neoffice — through the certified payroll the hub relays to: no XML of ours, so from "Validated" on, and a test send
//// unless the box is unticked (the hub refuses a real one it has not allowed). `method` is "transmit", or "retransmit"
//// for a declaration the institutions rejected. A send that waits for somebody comes back with who and why, shown in a
//// window; otherwise it runs in the background (minutes for a company) and its outcome comes back here. One request at a
//// time: a double click stacked two identical windows (screen test 07.12.2026).
function send_through_relay(frm, method) {
	frappe.prompt(
		{
			fieldname: "test",
			fieldtype: "Check",
			label: __("Send as a test (no real declaration)"),
			default: 1,
		},
		(values) => {
			if (frm._relay_asking) return;
			frm._relay_asking = true;
			frm.call({
				doc: frm.doc,
				method,
				args: { test: values.test },
				freeze: true,
				callback: (r) => {
					const answer = r.message || {};
					if (answer.sent === false) show_relay_blockers(frm, answer);
					else if (answer.queued) {
						frappe.show_alert(
							{
								message: __(
									"Sending through the certified payroll: it takes a few minutes. The outcome appears here and in the timeline."
								),
								indicator: "blue",
							},
							12
						);
					} else frm.reload_doc();
				},
				always: () => {
					frm._relay_asking = false;
				},
			});
		},
		__("Send through the certified payroll"),
		__("Send")
	);
}

//// Neoffice — the send through the certified payroll runs in the background (swissdec_declaration.py,
//// send_through_relay_in_background): its outcome reaches the form of whoever sent it, once per form.
function follow_relay_send(frm) {
	if (frm._relay_followed) return;
	frm._relay_followed = true;
	frappe.realtime.on("swissdec_relay_done", (data) => {
		if (!data || data.declaration !== frm.doc.name) return;
		frm.reload_doc();
		if (data.sent === false && !data.error) {
			show_relay_blockers(frm, data);
			return;
		}
		frappe.msgprint({
			title: __("Send through the certified payroll"),
			message: data.message,
			indicator: data.indicator || "blue",
		});
	});
}

//// Neoffice — the people a send through the certified payroll waits for, in one window of the desk's model (design
//// system §6.18) instead of a message of bare lines (Jérémy, 06.12.2026: « plus joli, avec des liens »). Each person opens
//// their record in a new tab, so the window stays; each reason links the page of the manual that says where it is filled
//// in, or says that Neoservice has to do it; « Check again » reruns the check alone (relay_readiness), nothing is sent.
function show_relay_blockers(frm, answer) {
	const d = new frappe.ui.Dialog({
		title: __("Before sending"),
		eyebrow: __("Certified payroll"),
		fields: [{ fieldtype: "HTML", fieldname: "people" }],
		primary_action_label: __("Check again"),
		primary_action: () => {
			frm.call("relay_readiness").then((r) => {
				const again = r.message || {};
				if (!(again.blocked || []).length) {
					d.hide();
					frappe.show_alert({
						message: __("Everything is ready: you can send the declaration."),
						indicator: "green",
					});
					return;
				}
				render(again);
			});
		},
	});
	const render = (state) => {
		const blocked = state.blocked || [];
		const people = new Set(blocked.map((row) => row.employee)).size;
		d.set_title(
			blocked.every((row) => row.ours)
				? __("The declaration cannot leave yet")
				: people === 1
				  ? __("1 person to complete before sending")
				  : __("{0} people to complete before sending", [people]),
		);
		d.fields_dict.people.$wrapper.html(relay_blockers_html(blocked));
	};
	if (answer.manual && typeof d.add_footer_link === "function") {
		d.add_footer_link(__("How to declare the salaries ↗"), () =>
			window.open(answer.manual, "_blank", "noopener"),
		);
	}
	render(answer);
	d.show();
}

//// Neoffice — one block per person (a person blocked in several months is listed once, with the months), one line per reason.
function relay_blockers_html(blocked) {
	const esc = frappe.utils.escape_html;
	const link = (href, text) =>
		`<a href="${esc(
			href,
		)}" target="_blank" rel="noopener" style="text-decoration: underline">${esc(text)} ↗</a>`;
	const people = new Map();
	for (const row of blocked) {
		const person = people.get(row.employee) || {
			employee: row.employee,
			name: row.employee_name || row.employee,
			reasons: new Map(),
		};
		const key = `${row.code}|${row.reason}`;
		const reason = person.reasons.get(key) || { ...row, periods: [] };
		if (row.period) reason.periods.push(row.period);
		person.reasons.set(key, reason);
		people.set(row.employee, person);
	}
	// The desk's own month names (moment keeps English on a French desk).
	const names = [
		"January",
		"February",
		"March",
		"April",
		"May",
		"June",
		"July",
		"August",
		"September",
		"October",
		"November",
		"December",
	];
	const month = (period) => `${__(names[Number(period.slice(5, 7)) - 1])} ${period.slice(0, 4)}`;
	const when = (periods) => {
		const sorted = [...new Set(periods)].sort();
		if (!sorted.length) return "";
		if (sorted.length === 1) return month(sorted[0]);
		return `${month(sorted[0])} – ${month(sorted[sorted.length - 1])}`;
	};
	const blocks = [...people.values()].map((person) => {
		const lines = [...person.reasons.values()].map((reason) => {
			// The reason on its line; under it, in grey, the months it holds and where it is fixed.
			const details = [];
			const period = when(reason.periods);
			if (period) details.push(esc(period));
			for (const component of reason.components || []) {
				//// Neoffice — the component is named in the language of the screen (its record keeps its English name:
				//// « Vacation Pay Credited » showed on a French desk, 07.12.2026); the link opens it by that name.
				details.push(
					link(frappe.utils.get_form_link("Salary Component", component), __(component)),
				);
			}
			if (reason.ours) {
				details.push(
					`<span class="indicator-pill gray">${__("To be done by Neoservice")}</span>`,
				);
			} else if (reason.help) {
				details.push(link(reason.help, __("How to fill it in")));
			}
			return `<li style="margin: 6px 0">
				<div>${esc(reason.reason)}</div>
				<div class="text-muted small" style="margin-top: 2px">${details.join(" · ")}</div>
			</li>`;
		});
		return `<div style="padding: 12px 0; border-top: 1px solid var(--border-color)">
			<a href="${esc(
				frappe.utils.get_form_link("Employee", person.employee),
			)}" target="_blank" rel="noopener"
				style="font-weight: 600; color: var(--text-color)">${esc(person.name)} ↗</a>
			<ul style="margin: 4px 0 0; padding-left: 18px">${lines.join("")}</ul>
		</div>`;
	});
	return `<p class="text-muted" style="margin-bottom: 8px">${__(
		"No declaration was sent. Complete these records, then check again.",
	)}</p>${blocks.join("")}`;
}
