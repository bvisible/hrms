app_name = "hrms"
app_title = "Frappe HR"
app_publisher = "Frappe Technologies Pvt. Ltd."
app_description = "Modern HR and Payroll Software"
app_email = "contact@frappe.io"
app_license = "GNU General Public License (v3)"
required_apps = ["frappe/erpnext"]
# //// Neoffice — our fork (upstream: http://github.com/frappe/hrms), so the desk source
# //// link and the version check point at the code the instances actually run.
source_link = "https://github.com/bvisible/hrms"
app_logo_url = "/assets/hrms/images/frappe-hr-logo.svg"
# //// Neoffice — upstream 16: "/desk/hr-setup". Our menu replaces the desk's own sidebars and the theme removes the
# //// workspaces that only serve them, « HR Setup » among them (neoffice_theme/migrations/cleanup_workspaces.py): that
# //// address opened « not found ». « HR » is the space of our menu, as on version-15 (/app/hr).
app_home = "/desk/hr"

add_to_apps_screen = [
	{
		"name": "hrms",
		# //// Neoffice — Neoffice branding on the apps screen (upstream: frappe-hr-logo.svg and
		# //// the title "Frappe HR"). Customer-facing strings follow the product, not upstream.
		"logo": "/assets/hrms/images/icon-humain-ressource-gestion.jpg",
		"title": "HR",
		"route": app_home,
		"setup_wizard_text": "Let's build a workplace your team will love.",
		"has_permission": "hrms.hr.utils.check_app_permission",
		"sequence_id": 2,
	}
]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/hrms/css/hrms.css"
app_include_js = [
	"hrms.bundle.js",
]
app_include_css = "hrms.bundle.css"
code_only_modules = {"HR": ["HR Setup"]}
app_include_icons = ["/assets/hrms/icons/module-icons.svg"]

# website

# include js, css files in header of web template
# web_include_css = "/assets/hrms/css/hrms.css"
# web_include_js = "/assets/hrms/js/hrms.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "hrms/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Employee": ["public/js/erpnext/employee.js", "public/js/erpnext/employee_overview.js"],
	"Company": "public/js/erpnext/company.js",
	"Department": "public/js/erpnext/department.js",
	"Timesheet": "public/js/erpnext/timesheet.js",
	"Payment Entry": "public/js/erpnext/payment_entry.js",
	"Journal Entry": "public/js/erpnext/journal_entry.js",
	"Delivery Trip": "public/js/erpnext/delivery_trip.js",
	"Bank Transaction": "public/js/erpnext/bank_transaction.js",
	# //// Neoffice — added: the Salary Component form fills its Swiss insurance-base flags
	# //// from the selected Swiss Wage Type (public/js/salary_component_swiss.js).
	"Salary Component": "public/js/salary_component_swiss.js",
	# //// Neoffice — added: frank a submitted payslip with a Swiss Post WebStamp printed in the
	# //// envelope window (public/js/salary_slip_swiss.js, regional/switzerland/webstamp.py).
	"Salary Slip": "public/js/salary_slip_swiss.js",
	# //// Neoffice — added: the careers page (hr/careers, neoffice-maintenance#1294) — the opening's
	# //// requested documents and Nora's criteria; the applicant's reading card.
	"Job Opening": "public/js/careers_job_opening.js",
	"Job Applicant": "public/js/careers_job_applicant.js",
}
# //// Neoffice — added: the Employee list's "Add" opens the hiring wizard instead of the full form
# //// (public/js/erpnext/employee_list.js), on a site that runs the Swiss payroll only — the boot
# //// says so (employee_wizard.extend_bootinfo); elsewhere "Add" keeps the form.
doctype_list_js = {"Employee": "public/js/erpnext/employee_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

calendars = ["Leave Application"]

# Generators
# ----------

# automatically create page for each record of this doctype
website_generators = ["Job Opening"]

website_route_rules = [
	{"from_route": "/hrms/<path:app_path>", "to_route": "hrms"},
	{"from_route": "/hr/<path:app_path>", "to_route": "roster"},
	# //// Neoffice — added: the careers page (hr/careers/pages.py, neoffice-maintenance#1294) serves
	# //// /jobs and its openings with the site's design, and takes the applications itself: upstream's
	# //// page (www/jobs) and web form (/job_application) stay in the app untouched, unreachable.
	{"from_route": "/jobs", "to_route": "careers"},
	{"from_route": "/jobs/<path:job_route>", "to_route": "careers/opening"},
	{"from_route": "/job_application", "to_route": "careers/legacy"},
	{"from_route": "/job_application/<path:legacy_path>", "to_route": "careers/legacy"},
]

# //// Neoffice — added: hrms declares its careers page as a website plugin (Builder's registry,
# //// builder/plugins.py): the site switches it on or off, /jobs answers 404 when it is off.
unpress_plugins = ["hrms.hr.careers.plugin.manifest"]
# //// Neoffice — added: the shop's sitemap index names /sitemap_jobs.xml (webshop seo/sitemaps.py).
sitemap_index_entries = ["hrms.hr.careers.seo.sitemap_index_entries"]
# //// Neoffice — added: the working time in the HR space's menu (hr/working_time/menu.py, neoffice-maintenance#2623):
# //// the agreements, the weeks and balances, the monthly statements. Neoffice's theme reads this hook to build a
# //// space's tab bar; without the theme nothing calls it.
neoffice_workspace_tabs = ["hrms.hr.working_time.menu.tabs"]
# //// Neoffice — added: where each step of the Swiss Payroll getting-started band leads
# //// (regional/switzerland/module_home.py, neoffice-maintenance#3759). Neoffice's theme reads this hook; without an
# //// address from the app every pill of the band opened /app. Without the theme nothing calls it.
neoffice_module_home = "hrms.regional.switzerland.module_home.config"
# Jinja
# ----------

# add methods and filters to jinja environment
jinja = {
	"methods": [
		"hrms.utils.get_country",
		# //// Neoffice — added: the Swiss print formats (pay slip, Form 11 certificate) call
		# //// these three from Jinja; upstream exposes get_country only.
		"hrms.payroll.doctype.swiss_salary_certificate.swiss_salary_certificate.get_barcode_data_for_print",
		"hrms.regional.switzerland.utils.get_component_rates_for_salary_slip",
		"hrms.regional.switzerland.utils.get_salary_slip_print_data",
		"hrms.regional.switzerland.utils.format_chf",
		# //// Neoffice — added: the print format of the monthly statement of the hours reads it in words
		# //// (hr/working_time/views.py, lot T, neoffice-maintenance#2623).
		"hrms.hr.working_time.views.statement_print_data",
	],
}

# Installation
# ------------

# before_install = "hrms.install.before_install"
# //// Neoffice — the Swiss payroll module (regional/switzerland) used to be provisioned by patches
# //// only, which install-app marks as done without running: a fresh site had no
# //// Salary Component.is_employer_contribution and every payroll query died (CI, 2026-09-03).
# //// The Custom Fields need nothing and are created at install; the wage types, salary
# //// components and salary structure need a company and are created when the setup wizard
# //// completes (setup_wizard_complete below). Both are idempotent.
after_install = [
	"hrms.install.after_install",
	"hrms.regional.switzerland.setup.make_custom_fields",
	"hrms.hr.careers.setup.after_migrate",  # //// Neoffice — the careers page's fields and defaults (#1294)
	"hrms.hr.working_time.setup.after_migrate",  # //// Neoffice — the Employee fields of the working time (lot T)
]
after_migrate = [
	"hrms.setup.update_select_perm_after_install",
	# //// Neoffice — make_custom_fields also runs here, not only at install. It was
	# //// after_install only, so any Swiss custom field added later never reached an
	# //// EXISTING instance: the code read it, the column did not exist, and the feature
	# //// was silently inert until someone reinstalled. Found on 2026-09-22 adding
	# //// Employee.ch_avs_status. create_custom_fields(update=True) is idempotent, so
	# //// replaying it on every migrate is cheap and keeps the fleet aligned.
	"hrms.regional.switzerland.setup.make_custom_fields",
	# //// Neoffice — the wage types added to the catalogue since (1205, 1206, 1168 on 2026-09-24)
	# //// before the components that point at them: only the missing ones, and only on a site
	# //// with the Swiss payroll (a site without it gets no catalogue).
	"hrms.regional.switzerland.setup.ensure_swiss_wage_types",
	# //// Neoffice — same reason for the salary components: a component added to the
	# //// definitions never reached an already-provisioned site (LAAC, 2026-09-22).
	"hrms.regional.switzerland.setup.ensure_swiss_salary_components",
	"hrms.regional.switzerland.setup.ensure_swiss_workspace_hierarchy",
	# //// Neoffice — the careers page's Custom Fields, sources and defaults, idempotent like the
	# //// Swiss ones above (hr/careers/setup.py, neoffice-maintenance#1294).
	"hrms.hr.careers.setup.after_migrate",
	# //// Neoffice — the working time's Employee fields (the labour agreement, the extension agreed in
	# //// writing), idempotent like the ones above (hr/working_time/setup.py, lot T, neoffice-maintenance#2623).
	"hrms.hr.working_time.setup.after_migrate",
]

setup_wizard_requires = "assets/hrms/js/setup_wizard.js"
setup_wizard_stages = "hrms.setup_wizard.get_setup_stages"
setup_wizard_complete = [
	"hrms.subscription_utils.update_erpnext_access",
	"hrms.regional.switzerland.setup.setup_after_wizard",  # //// Neoffice — see after_install above
]

# //// Neoffice — 2026-11-10: the apps that announce variable pay for a month (a commission statement, a bonus
# //// sheet) name a function here, `provider(company, year, month) -> [{key, employee, wage_type_code, amount,
# //// reason}]`; the monthly cycle's preflight warns about what is announced and not on the payroll yet
# //// (hrms.regional.switzerland.variable_pay). This app names one: the working time that pays (working_time_pay.lines_of).
variable_pay_providers = ["hrms.regional.switzerland.working_time_pay.lines_of"]

# //// Neoffice (16) — one list, ours and upstream's: a second assignment would drop ours.
extend_bootinfo = [
	"hrms.utils.extend_bootinfo",
	"hrms.regional.switzerland.employee_wizard.extend_bootinfo",
]

# Uninstallation
# ------------

before_uninstall = "hrms.uninstall.before_uninstall"
# after_uninstall = "hrms.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "hrms.utils.before_app_install"
after_app_install = "hrms.setup.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

before_app_uninstall = "hrms.setup.before_app_uninstall"
# after_app_uninstall = "hrms.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "hrms.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# //// Neoffice — an employee reads their own Swiss salary certificates (mobile app, portal):
# //// validated ones only, never a colleague's. The Employee DocPerm grants read and print;
# //// these two hooks narrow it to the employee's own records.
permission_query_conditions = {
	"PWA Notification": "hrms.hr.doctype.pwa_notification.pwa_notification.get_permission_query_conditions",
	"Swiss Salary Certificate": "hrms.payroll.doctype.swiss_salary_certificate.swiss_salary_certificate.get_permission_query_conditions",
	# //// Neoffice — an employee reads their own monthly working-time statements, never a colleague's (lot T, #2623).
	"Working Time Statement": "hrms.hr.working_time.statement.get_permission_query_conditions",
	# //// Neoffice — an employee reads their own closings of the yearly balance, never a colleague's (lot T, #2623).
	"Working Time Closing": "hrms.hr.working_time.closing.get_permission_query_conditions",
}

has_permission = {
	# //// Neoffice — ERPNext 16 lets HR Manager write the whole company: the HR fields only (hrms.overrides.company_hr_fields).
	"Company": "hrms.overrides.company_hr_fields.has_permission",
	"PWA Notification": "hrms.hr.doctype.pwa_notification.pwa_notification.has_permission",
	"Swiss Salary Certificate": "hrms.payroll.doctype.swiss_salary_certificate.swiss_salary_certificate.has_permission",
	"Working Time Statement": "hrms.hr.working_time.statement.has_permission",  # //// Neoffice — lot T, as above
	"Working Time Closing": "hrms.hr.working_time.closing.has_permission",  # //// Neoffice — lot T, as above
}

has_upload_permission = {"Employee": "erpnext.setup.doctype.employee.employee.has_upload_permission"}

# DocType Class
# ---------------
# Override standard doctype classes

override_doctype_class = {
	"Employee": "hrms.overrides.employee_master.EmployeeMaster",
	"Timesheet": "hrms.overrides.employee_timesheet.EmployeeTimesheet",
	"Payment Entry": "hrms.overrides.employee_payment_entry.EmployeePaymentEntry",
	"Project": "hrms.overrides.employee_project.EmployeeProject",
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	# //// Neoffice — added: the careers page (hr/careers/events.py, neoffice-maintenance#1294): a clean
	# //// route and the reading grid's history on the opening, its share picture, the menu entry
	# //// following what is published, and the retention clock of an application.
	"Job Opening": {
		"validate": "hrms.hr.careers.events.job_opening_validate",
		"on_update": "hrms.hr.careers.events.job_opening_on_update",
		"on_trash": "hrms.hr.careers.events.job_opening_on_trash",
		# //// Neoffice (16) — upstream's telemetry key, merged into ours (one key per DocType).
		"after_insert": "hrms.telemetry.on_milestone_insert",
	},
	"Job Applicant": {
		"validate": "hrms.hr.careers.events.job_applicant_validate",
	},
	"Website Plugin": {
		"on_update": "hrms.hr.careers.events.website_plugin_on_update",
	},
	# //// Neoffice — 2026-09-24: a Swiss company values the vacation paid at the exit from the salary
	# //// (divisor, after-contract or calendar days), not a fixed amount typed on the structure.
	"Leave Encashment": {
		"validate": "hrms.regional.switzerland.vacation.value_leave_encashment",
	},
	# //// Neoffice — 2026-11-10: variable pay (a commission, a bonus) is imported as Additional Salaries keyed
	# //// by ch_variable_pay_key; the core has no guard against paying one twice, ours refuses the second
	# //// (hrms.regional.switzerland.variable_pay).
	"Additional Salary": {
		"before_insert": "hrms.regional.switzerland.variable_pay.refuse_duplicate_key",
	},
	"User": {
		"validate": "hrms.overrides.employee_master.update_approver_user_roles",
	},
	"Company": {
		"onload": "hrms.overrides.company_hr_fields.tell_the_form",  # //// Neoffice — what HR may change there
		"validate": "hrms.overrides.company.validate_default_accounts",
		"on_update": [
			# //// Neoffice — added: the holiday list chosen on the file is the one hrms 16 reads.
			"hrms.regional.switzerland.public_holidays.follow_the_chosen_holiday_list",
			"hrms.overrides.company.make_company_fixtures",
			"hrms.overrides.company.set_default_hr_accounts",
			"hrms.overrides.company.set_expense_claim_type_accounts",
		],
		"on_trash": "hrms.overrides.company.handle_linked_docs",
	},
	"Holiday List": {
		"on_update": "hrms.utils.holiday_list.invalidate_cache",
		"on_trash": "hrms.utils.holiday_list.invalidate_cache",
	},
	"Timesheet": {"validate": "hrms.hr.utils.validate_active_employee"},
	"Payment Entry": {
		"on_submit": "hrms.hr.doctype.expense_claim.expense_claim.update_payment_for_expense_claim",
		"on_cancel": "hrms.hr.doctype.expense_claim.expense_claim.update_payment_for_expense_claim",
		"on_update_after_submit": "hrms.hr.doctype.expense_claim.expense_claim.update_payment_for_expense_claim",
	},
	"Unreconcile Payment": {
		"on_submit": "hrms.hr.doctype.expense_claim.expense_claim.update_payment_for_expense_claim",
	},
	"Journal Entry": {
		"validate": "hrms.hr.doctype.expense_claim.expense_claim.validate_expense_claim_in_jv",
		# //// Neoffice — added: the entry of a Swiss insurer statement is cancelled with the statement,
		# //// never alone (hrms.regional.switzerland.insurer_statements).
		"before_cancel": "hrms.regional.switzerland.insurer_statements.prevent_cancel_of_statement_entry",
		"on_submit": [
			"hrms.hr.doctype.expense_claim.expense_claim.update_payment_for_expense_claim",
			"hrms.hr.doctype.full_and_final_statement.full_and_final_statement.update_full_and_final_statement_status",
			"hrms.payroll.doctype.salary_withholding.salary_withholding.update_salary_withholding_payment_status",
		],
		"on_update_after_submit": "hrms.hr.doctype.expense_claim.expense_claim.update_payment_for_expense_claim",
		"on_cancel": [
			"hrms.hr.doctype.expense_claim.expense_claim.update_payment_for_expense_claim",
			"hrms.payroll.doctype.salary_slip.salary_slip.unlink_ref_doc_from_salary_slip",
			"hrms.hr.doctype.full_and_final_statement.full_and_final_statement.update_full_and_final_statement_status",
			"hrms.payroll.doctype.salary_withholding.salary_withholding.update_salary_withholding_payment_status",
			# //// Neoffice — added: a cancelled Swiss salary or salary payment entry releases the
			# //// slips it booked (hrms.regional.switzerland.accounting).
			"hrms.regional.switzerland.accounting.release_slips_of_cancelled_entry",
		],
	},
	"Loan": {"validate": "hrms.hr.utils.validate_loan_repay_from_salary"},
	"Employee": {
		"validate": [
			"hrms.overrides.employee_master.validate_onboarding_process",
			# //// Neoffice — added (30.12.2026): a new employee is counted as their company counts its hours.
			"hrms.hr.working_time.company.follow_the_company",
		],
		"on_update": [
			"hrms.overrides.employee_master.update_approver_role",
			# //// Neoffice — added: as on Company, the holiday list chosen on the file.
			"hrms.regional.switzerland.public_holidays.follow_the_chosen_holiday_list",
			"hrms.overrides.employee_master.publish_update",
			# //// Neoffice — added: Swiss law has arrivals/changes/departures announced to the
			# //// insurers (EMA), so an Employee change opens the notification.
			"hrms.regional.switzerland.ema_hooks.detect_ema_changes",
		],
		"after_insert": [
			"hrms.overrides.employee_master.update_job_applicant_and_offer",
			"hrms.telemetry.on_milestone_insert",
			"hrms.telemetry.on_employee_from_job_offer",
		],
		"on_trash": "hrms.overrides.employee_master.update_employee_transfer",
		"after_delete": "hrms.overrides.employee_master.publish_update",
	},
	"Project": {"validate": "hrms.controllers.employee_boarding_controller.update_employee_boarding_status"},
	"Task": {"on_update": "hrms.controllers.employee_boarding_controller.update_task"},
	# //// Neoffice — added: upstream has no Salary Slip doc_event. Ours computes the Swiss
	# //// social contributions and the source tax at validate, before the totals are frozen.
	"Salary Slip": {
		"validate": [
			"hrms.regional.switzerland.payroll_hooks.update_swiss_social_contributions",
			# //// Neoffice — added: a message when the month's pay that counts stays under the minimum of the
			# //// person's agreement (hr/working_time/minimum.py, lot T, neoffice-maintenance#2623): a warning,
			# //// never a refusal nor a change of the pay.
			"hrms.hr.working_time.minimum.warn_on_slip",
		],
		# //// Neoffice — added: a slip booked by the Swiss payroll accounting is corrected
		# //// through its journal entries; cancelling it alone would leave the ledger wrong.
		"before_cancel": "hrms.regional.switzerland.accounting.prevent_cancel_of_booked_slip",
		# //// Neoffice (16) — upstream 16 added a "Salary Slip" key for its telemetry: merged here (one key per DocType).
		"on_submit": "hrms.telemetry.on_milestone_submit",
	},
	# ---- Usage telemetry: recurring feature usage (see hrms/telemetry.py) ----
	"Leave Application": {"on_submit": "hrms.telemetry.on_leave_application_submit"},
	"Expense Claim": {"on_submit": "hrms.telemetry.on_expense_claim_submit"},
	"Attendance Request": {"on_submit": "hrms.telemetry.on_attendance_request_submit"},
	"Shift Request": {"on_submit": "hrms.telemetry.on_shift_request_submit"},
	"Employee Checkin": {"after_insert": "hrms.telemetry.on_employee_checkin"},
	"Payroll Entry": {"on_submit": "hrms.telemetry.on_payroll_entry_submit"},
	"Job Offer": {
		"on_submit": "hrms.telemetry.on_job_offer_submit",
		"on_change": "hrms.telemetry.on_job_offer_change",
	},
	"Appraisal": {"on_submit": "hrms.telemetry.on_appraisal_submit"},
	"Interview": {"on_submit": "hrms.telemetry.on_interview_submit"},
	# ---- Activation telemetry: post-install setup funnel (first-time milestones) ----
	"Shift Type": {"after_insert": "hrms.telemetry.on_milestone_insert"},
	"Leave Type": {"after_insert": "hrms.telemetry.on_milestone_insert"},
	"Salary Structure": {"after_insert": "hrms.telemetry.on_milestone_insert"},
	# //// Neoffice (16) — upstream's "Job Opening" and "Salary Slip" telemetry keys are merged into ours above (one key per DocType).
	"Appraisal Cycle": {"after_insert": "hrms.telemetry.on_milestone_insert"},
	"Employee Onboarding": {"after_insert": "hrms.telemetry.on_milestone_insert"},
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	# //// Neoffice — added: the careers page's reading queue and the recruiter e-mails that waited
	# //// too long (hr/careers/review.py, neoffice-maintenance#1294).
	"cron": {
		"*/5 * * * *": ["hrms.hr.careers.review.run_due"],
	},
	"all": [
		"hrms.hr.doctype.interview.interview.send_interview_reminder",
	],
	"hourly": [
		# //// Neoffice — added: Swissdec transmissions are asynchronous; this polls the gateway
		# //// for the ones still pending.
		"hrms.regional.switzerland.swissdec_transmitter.poll_pending_transmissions",
	],
	"hourly_long": [
		"hrms.hr.doctype.shift_type.shift_type.update_last_sync_of_checkin",
		"hrms.hr.doctype.shift_type.shift_type.process_auto_attendance_for_all_shifts",
		"hrms.hr.doctype.shift_schedule_assignment.shift_schedule_assignment.process_auto_shift_creation",
	],
	"daily": [
		"hrms.controllers.employee_reminders.send_birthday_reminders",
		"hrms.controllers.employee_reminders.send_work_anniversary_reminders",
		"hrms.hr.doctype.interview.interview.send_daily_feedback_reminder",
		"hrms.hr.doctype.shift_assignment.shift_assignment.mark_expired_shift_assignments_as_inactive",
		"hrms.hr.doctype.job_opening.job_opening.close_expired_job_openings",
		# //// Neoffice — added (#1294): the menu entry after the openings closed above, and the
		# //// applications past their retention date deleted (hr/careers/retention.py).
		"hrms.hr.careers.plugin.sync_menu",
		"hrms.hr.careers.retention.purge_expired",
		# //// Neoffice — added: fetches the new ESTV source-tax tariffs when the cantons publish
		# //// them — a stale tariff silently withholds the wrong amount.
		"hrms.regional.switzerland.source_tax.auto_fetch_new_tariffs",
		# //// Neoffice — added (05.12.2026): a holiday list somebody is planned against gets its next year
		# //// six months before it ends: its weekly days and the canton's public holidays.
		"hrms.regional.switzerland.public_holidays.extend_holiday_lists_in_use",
		"hrms.telemetry.capture_daily_attendance_pulse",
	],
	"daily_long": [
		"hrms.hr.doctype.leave_ledger_entry.leave_ledger_entry.process_expired_allocation",
		"hrms.hr.utils.generate_leave_encashment",
		"hrms.hr.utils.allocate_earned_leaves",
		# //// Neoffice — the working time's weeks (the last one and this one) written each night from the clock and
		# //// the confirmed rules of each employee's labour agreement (hr/working_time/store.py, lot T, #2623).
		"hrms.hr.working_time.store.record_recent_weeks",
	],
	"weekly": ["hrms.controllers.employee_reminders.send_reminders_in_advance_weekly"],
	"monthly": [
		"hrms.controllers.employee_reminders.send_reminders_in_advance_monthly",
		# //// Neoffice — the Swiss payroll's holiday lists hold this year and the next: the public
		# //// holidays of each new year are written before it starts (public_holidays.py).
		"hrms.regional.switzerland.public_holidays.top_up_holiday_lists",
	],
}

advance_payment_payable_doctypes = ["Leave Encashment", "Gratuity", "Employee Advance"]

invoice_doctypes = ["Expense Claim"]

period_closing_doctypes = ["Payroll Entry"]

accounting_dimension_doctypes = [
	"Expense Claim",
	"Expense Claim Detail",
	"Expense Taxes and Charges",
	"Payroll Entry",
	"Leave Encashment",
]

bank_reconciliation_doctypes = ["Expense Claim"]

audit_trail_doctypes = ["Expense Claim", "Payroll Entry", "Salary Slip", "Leave Encashment", "Gratuity"]

# Testing
# -------

before_tests = "hrms.tests.test_utils.before_tests"

# Overriding Methods
# -----------------------------

# get matching queries for Bank Reconciliation
get_matching_queries = "hrms.hr.utils.get_matching_queries"

regional_overrides = {
	"India": {
		"hrms.hr.utils.calculate_annual_eligible_hra_exemption": "hrms.regional.india.utils.calculate_annual_eligible_hra_exemption",
		"hrms.hr.utils.calculate_hra_exemption_for_period": "hrms.regional.india.utils.calculate_hra_exemption_for_period",
		"hrms.hr.utils.calculate_tax_with_marginal_relief": "hrms.regional.india.utils.calculate_tax_with_marginal_relief",
	},
	# //// Neoffice — added: upstream ships the "India" overrides only. Ours route the LPP and
	# //// AC computations to the Swiss module.
	"Switzerland": {
		"hrms.regional.switzerland.utils.get_lpp_contribution": "hrms.regional.switzerland.utils.calculate_lpp_contribution",
		"hrms.regional.switzerland.utils.get_ac_contribution": "hrms.regional.switzerland.utils.calculate_ac_contribution",
	},
}

# ERPNext doctypes for Global Search
global_search_doctypes = {
	"Default": [
		{"doctype": "Salary Slip", "index": 19},
		{"doctype": "Leave Application", "index": 20},
		{"doctype": "Expense Claim", "index": 21},
		{"doctype": "Employee Grade", "index": 37},
		{"doctype": "Job Opening", "index": 39},
		{"doctype": "Job Applicant", "index": 40},
		{"doctype": "Job Offer", "index": 41},
		{"doctype": "Salary Structure Assignment", "index": 42},
		{"doctype": "Appraisal", "index": 43},
	],
}

# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "hrms.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
override_doctype_dashboards = {
	"Employee": "hrms.overrides.dashboard_overrides.get_dashboard_for_employee",
	"Holiday List": "hrms.overrides.dashboard_overrides.get_dashboard_for_holiday_list",
	"Task": "hrms.overrides.dashboard_overrides.get_dashboard_for_project",
	"Project": "hrms.overrides.dashboard_overrides.get_dashboard_for_project",
	"Timesheet": "hrms.overrides.dashboard_overrides.get_dashboard_for_timesheet",
	"Bank Account": "hrms.overrides.dashboard_overrides.get_dashboard_for_bank_account",
}

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

ignore_links_on_delete = ["PWA Notification"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"hrms.auth.validate"
# ]

# Translation
# --------------------------------

# Make link fields search translated document names for these DocTypes
# Recommended only for DocTypes which have limited documents with untranslated names
# For example: Role, Gender, etc.
# translated_search_doctypes = []

company_data_to_be_ignored = [
	"Salary Component Account",
	"Expense Claim Account",
	"Salary Structure",
	"Salary Structure Assignment",
	"Payroll Period",
	"Income Tax Slab",
	"Leave Period",
	"Leave Policy Assignment",
	"Employee Onboarding Template",
	"Employee Separation Template",
]

# List of apps whose translatable strings should be excluded from this app's translations.
ignore_translatable_strings_from = ["frappe", "erpnext"]
employee_holiday_list = ["hrms.utils.holiday_list.get_holiday_list_for_employee"]
export_python_type_annotations = True
require_type_annotated_api_methods = True
repost_allowed_doctypes = ["Expense Claim"]
