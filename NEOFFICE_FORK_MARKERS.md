# NEOFFICE_FORK_MARKERS.md

Map of what this repository changes in code it did not write. The rule (`CLAUDE.md`,
"mark every change to code that is not ours") is that every changed hunk carries a
`//// Neoffice` comment saying **why**, so that `grep -rn "////"` gives the whole
divergence at the next upstream merge. This file holds the half of the map that cannot
live in a comment: JSON DocTypes, XSD, `.env` samples, committed build artifacts and
deleted files. `scripts/fork_markers.py check` reads it and accepts a non-commentable
file when its **full path** appears here.

---

## hrms

### Base and attribution (measured 2026-09-04)

> **2026-12-25: the base of the 15 line is `d323406383`** (tag `v15.64.14`), that of the 16 line `e1cfb4c16c` (tag `v16.62.0`);
> see the merge records at the end.
>
> **2026-12-11: the base is now `845a2c4e500a1a500552591cd1acfa043f5830c2`** (`chore(release): Bumped to Version 15.64.12`,
> tag `v15.64.12`, 2026-12-08), after the merges of v15.64.3 to v15.64.8 (October and November) and of 15.64.8 to 15.64.12
> (57 upstream commits, one conflict, `.github/workflows/assets.yml`). The table below is the measure of 2026-09-04.
> Next merge: `git merge-tree --write-tree origin/version-15 upstream/version-15`.

| fact | value |
|---|---|
| fork | `bvisible/hrms`, branch `version-15` |
| upstream | `frappe/hrms`, branch `version-15` |
| **BASE** (last upstream commit contained in ours) | `fa4e55c11b` — `chore(release): Bumped to Version 15.63.3`, tag `v15.63.3`, 2026-08-20 |
| our commits since BASE | **168** |
| upstream commits since BASE not in ours | **10** (up to `b2d9a3cc7`, v15.63.4) |
| files we changed since BASE | 353 (317 added, 29 modified, 7 deleted) |

**How BASE was established** — not from the branch name. `upstream/version-15`,
`upstream/develop`, `upstream/version-15-hotfix` and `upstream/version-14` are none of
them an ancestor of `origin/version-15` (`git merge-base --is-ancestor` = NO for all
four), so our branch contains no upstream tip whole. The merge-base with
`upstream/version-15` and with `upstream/version-15-hotfix` is the same commit,
`fa4e55c11b`; the merge-base with `upstream/develop` (`1607f9a6a8`) is an **ancestor**
of it, so `version-15` is genuinely the closest upstream branch and its merge-base is
the base. `git branch -r --contains` confirms the commit lives on `upstream/version-15`
and `upstream/version-15-hotfix`.

**Attribution** — the 168 commits of `origin/version-15 ^BASE ^upstream/version-15` are
ours: 141 by Jérémy Christillin, 19 by bVisible/bvisible, 4 by `neoffice-fork-bot`,
3 by `github-actions[bot]` (the committed SPA build), 1 Neoffice, 1 NeoService; dates
2023-11-01 → 2026-09-04. **Zero `(cherry picked from commit …)` line**: this fork holds
no upstream backport, so no hunk needs the `backport of upstream <sha>` wording.
`git blame` (without `-w`) on the unmarked hunks pointed at those same commits.

### What is our own module

`hrms/regional/switzerland/**` and `hrms/payroll/doctype/swiss_*` +
`hrms/payroll/doctype/swissdec_*` + `cross_border_telework_log` are **additions**: the
Swiss payroll (AVS/AC/LAA/LPP, ESTV source tax, Lohnausweis, Swissdec transmission).
Every added source file carries a `//// Neoffice — added file` header; the JSON that
comes with them is listed below.

`hrms/hr/careers/**`, `hrms/www/careers/**`, `hrms/www/sitemap_jobs.*`, `hrms/templates/careers/**`,
`hrms/templates/emails/careers_*`, `hrms/public/{css,js}/careers*` and the doctypes below are the
**careers page** (neoffice-maintenance#1294, 2026-10-07): /jobs and its openings drawn with the
site's design, the application endpoint, Nora's reading of each application. `hrms/utils/nora.py` is the
one door from hrms to a language model (Nora only, #1295). Its fields on Job Opening, Job Applicant and
Website Profile are Custom Fields (`hr/careers/setup.py`), like the Swiss ones.

`hrms/hr/working_time/**` and the doctypes `labour_agreement`, `labour_agreement_rule`, `working_time_week`, `working_time_statement`, `working_time_closing` and `working_time_correction` are the **working-time
engine** (lot T, neoffice-maintenance#2623, 2026-11-13): a labour agreement the client creates or copies from a
template, whose lines the engine reads only once a person confirmed them. The templates (`working_time/templates/*.json`)
are public texts turned into data, one line per rule with its source; the engine names no trade. Its Employee
fields (the agreement, the written extension, the contract hours; for the minimum wage the category, the start of
professional experience, the zone, the canton of work and the agreed reduction) and the Salary Component field
`counts_toward_minimum_wage` are Custom Fields (`hr/working_time/setup.py`), like the Swiss ones. The check of the
minimum wage (`working_time/minimum.py`) adds a second `validate` to the Salary Slip doc_events: a message, never a
refusal nor a change of the pay.

### The Swiss fields are Custom Fields, not JSON edits — keep it that way

`hrms/regional/switzerland/setup.py` declares **101 Custom Fields** (counted 2026-12-07) through
`create_custom_fields`, so nothing Swiss is written into an upstream DocType JSON:

| DocType | Custom Fields |
|---|---|
| Employee | 53 (`ch_permit_type`, `ch_avs_number`, `ch_qst_*` with `ch_qst_municipality`, `ch_is_cross_border`, …) |
| Salary Component | 17 (`ch_wage_type`, `is_employer_contribution`, `ch_subject_to_*`, …) |
| Salary Slip | 14 (`ch_qst_section`, `ch_qst_tariff_code`, `ch_qst_canton`, `ch_contribution_bases`, `ch_vacation_credit`, …) |
| Company | 13 (`ch_default_social_insurance_config`, `ch_payroll_booking_method`, `ch_uid_bfs`, `ch_contact_*`, …) |
| Additional Salary | 2 (`ch_variable_pay_key`, `ch_variable_pay_reason`) |
| Salary Component Account | 1 (`ch_expense_account`) |
| Holiday List | 1 (`ch_no_next_year`) |

Three edits escaped that discipline and **should become Property Setters** at the next
merge (they are field-level edits inside upstream JSON, which is what conflicts):

- `hrms/payroll/doctype/salary_slip/salary_slip.json` — `default_print_format` added
- `hrms/hr/doctype/hr_settings/hr_settings.json` — `hidden` on one field
- `hrms/hr/doctype/expense_claim_type/expense_claim_type.json` — `in_list_view` on two fields

### Modified upstream JSON — field by field

#### `hrms/payroll/doctype/salary_slip/salary_slip.json`
- **added** top-level key `default_print_format: "Salary Slip Swiss"` — a Swiss pay slip must be printed with the Swiss layout out of the box.
- no field added, none removed, none changed.
- **should be a Property Setter** (`Salary Slip` / `default_print_format`) so the DocType JSON stays upstream's.

#### `hrms/hr/doctype/hr_settings/hr_settings.json`
- field `emp_created_by` (Select "Naming Series / Employee Number / Full Name"): **`hidden` 0 → 1**. Employee numbering is imposed by the Neoffice setup, not left to the customer.
- no field added, none removed.
- **should be a Property Setter** (`HR Settings` / `emp_created_by` / `hidden`).

#### `hrms/hr/doctype/expense_claim_type/expense_claim_type.json`
- field `description` (Small Text): `in_list_view` absent → **0**.
- field `deferred_expense_account` (Check): `in_list_view` absent → **0**.
- plus a trailing newline at end of file (upstream ships the file without one).
- both are the null → 0 normalisation a desk save writes back; **should be Property Setters**, or simply dropped at the merge — they change nothing.

#### `hrms/hr/module_onboarding/human_resource/human_resource.json`
- `documentation_url`: `https://docs.erpnext.com/…/human-resources` → `neoffice.io/help` — our customers must not be sent to the ERPNext manual.
- `steps`: removed `Create Employee`; added `Add Your First Swiss Employee` (in its place) and `Set Up Swiss Payroll` (at the end).
- `modified` bumped so the fixture re-imports.

#### `hrms/payroll/module_onboarding/payroll/payroll.json`
- `documentation_url`: `https://frappehr.com/docs/v14/en/payroll-entry` → `neoffice.io/help`. Nothing else.

#### `hrms/hr/onboarding_step/create_holiday_list/create_holiday_list.json`
- `action`: `Show Form Tour` → `Create Entry`. The form tours were never translated into French, so they show an English overlay to a Suisse-romande customer; a plain "create the record" step does not.

#### `hrms/hr/onboarding_step/create_leave_type/create_leave_type.json`
- `action`: `Show Form Tour` → `Create Entry` (same reason as above).

#### `hrms/hr/onboarding_step/create_leave_allocation/create_leave_allocation.json`
- `action`: `Show Form Tour` → `Create Entry`; `show_full_form`: 0 → 1 (the quick-entry dialog does not carry the fields the step is about).

#### `hrms/hr/onboarding_step/create_leave_application/create_leave_application.json`
- `action`: `Show Form Tour` → `Create Entry`; `show_full_form`: 0 → 1 (same reason).

#### `hrms/hr/onboarding_step/hr_settings/hr_settings.json`
- `action`: `Show Form Tour` → `Update Settings` (same reason).

#### `hrms/hr/onboarding_step/data_import/data_import.json`
- `action`: `Watch Video` → `Go to Page`; `video_url` emptied (it pointed at an English YouTube video); **added** `path: /app/data-import`, `callback_title: "Data Import"`, `intro_video_url: ""`.

#### `hrms/hr/workspace/hr/hr.json`
- the workspace was rebuilt: `content` rewritten (chart block dropped, "Your Shortcuts" → "Quick Access", a `Swiss Payroll` shortcut added first), `charts` emptied, `links` regrouped by card, `icon` `hr` → `lucide-briefcase`, `restrict_to_domain` "" → `HR`, `sequence_id` 8 → 30, `idx` 0 → 2.
- **added** keys `custom_blocks`, `number_cards`, `indicator_color`, `is_hidden`; **removed** `parent_page`.
- ⚠️ the `shortcuts` rows carry `parent`/`parentfield`/`parenttype` — child-document metadata a desk export leaked into the fixture. Harmless but not upstream's shape; drop it if the file is rewritten.

#### `hrms/hr/workspace/expense_claims/expense_claims.json`
- `content` rewritten (chart and spacer dropped, "Your Shortcuts" → "Quick Access"), `charts` emptied, `icon` `expenses` → `lucide-receipt`, `sequence_id` 8 → 33, `idx` 0 → 1, `creation` and `modified` bumped.
- **added** keys `indicator_color: green`, `restrict_to_domain: HR`.

#### `hrms/payroll/workspace/payroll/payroll.json`
- `content` rewritten (onboarding and chart blocks dropped, "Quick Access" header, Salary Slip / Payroll Entry shortcuts with a Draft counter), `charts` emptied, `links` regrouped, `icon` `money-coins-1` → `lucide-banknote`, `restrict_to_domain` "" → `HR`, `sequence_id` 15 → 31.
- **`parent_page` "" → `Swiss Payroll`**: upstream's Payroll workspace becomes a child of ours. This is the single line that decides the desk tree — restoring upstream's empty value moves Payroll back to the root.
- **added** keys `custom_blocks`, `number_cards`, `indicator_color: green`, `is_hidden`.

#### `package.json`
- `scripts.build` guarded: it now skips the vite build when `hrms/public/{frontend,roster}/assets` are already there, unless `FORCE_REBUILD` is set; **added** `scripts.build:force` with upstream's unconditional command.
- why: the build outputs are committed on this branch (commit-the-build), and a 4 GB client instance OOMs on vite. CI calls `build:force`.

#### `frontend/package.json`
- `scripts.build`: prefixed with `NODE_OPTIONS=--max-old-space-size=4096`; **added** `scripts.build:force` with the same command, called by `.github/workflows/build-frontend.yml`.
- same reason: the PWA build does not fit in Node's default heap on the CI runner.

#### `hrms/hr/doctype/leave_ledger_entry/leave_ledger_entry.json`
- **removed** the `All` permission row (`if_owner`, with read, write, create, submit and delete). Upstream gives it to every signed-in account, portal customers included, who could then create and submit lines of their own leave balance (neoffice-maintenance#432). Every real entry comes from `create_leave_ledger_entry()`, which ignores permissions, so no flow needs the row.
- `modified` bumped so that sites re-import the permissions. The frozen `Custom DocPerm` copy most sites hold (it outranks this JSON) is removed by neoffice_custom_fields, with the other open grants of neoffice-maintenance#431, and its permission sync refuses the row from then on.
- at a merge, **keep ours**: upstream still ships the row (version-15 and develop, checked 2026-09-14).

### Deleted upstream files

Seven upstream workspaces were removed, their content folded into two of ours. At a
merge, git will offer to bring them back — **do not take them**, or the desk shows both
the old and the new tree:

- `hrms/hr/workspace/leaves/leaves.json` → folded into `Leaves and Attendance`
- `hrms/hr/workspace/shift_&_attendance/shift_&_attendance.json` → folded into `Leaves and Attendance`
- `hrms/hr/workspace/recruitment/recruitment.json` → folded into `Recruitment & Performance`
- `hrms/hr/workspace/performance/performance.json` → folded into `Recruitment & Performance`
- `hrms/hr/workspace/employee_lifecycle/employee_lifecycle.json` → folded into `HR`
- `hrms/payroll/workspace/salary_payout/salary_payout.json` → folded into `Payroll`
- `hrms/payroll/workspace/tax_&_benefits/tax_&_benefits.json` → folded into `Payroll`

### Added files with no comment syntax

Every path below is **added** by this fork; upstream has no equivalent.

- `hrms/hr/doctype/careers_settings/careers_settings.json` — Single, 13 fields, perms HR Manager + System Manager — the settings of the careers page (unsolicited applications, recipients, Nora's reading, retention), headed by the page's status and its on/off switch (`careers_settings.js`, the plugin's own switch through `plugin.set_page_enabled`).
- `hrms/hr/doctype/labour_agreement/labour_agreement.json` — DocType, 13 fields (its screen in an HTML field, drawn by `labour_agreement.js`), links Company/Labour Agreement Rule, perms HR Manager + HR User (read) — a labour agreement (collective agreement, standard contract, company rules or the law alone) and its lines.
- `hrms/hr/doctype/labour_agreement_rule/labour_agreement_rule.json` — Child table, 14 fields, links User — one rule of an agreement: its value (JSON), its source, its state and who confirmed it when.
- `hrms/hr/doctype/working_time_statement/working_time_statement.json` — DocType, 40 fields, links Employee/Labour Agreement/User, perms HR Manager + HR User (read) + Employee (read, own only through `has_permission` and `permission_query_conditions`) — the monthly statement of the hours: established, countersigned or remarked, given, kept; its `default_print_format` is `Working Time Statement` (our own doctype: no Property Setter needed).
- `hrms/hr/doctype/working_time_closing/working_time_closing.json` — DocType, 21 fields, links Employee/Labour Agreement/User, perms HR Manager + HR User (read) + Employee (read, own only through `has_permission` and `permission_query_conditions`) — the closing of a yearly balance of hours: each side decides what becomes of its share.
- `hrms/hr/doctype/working_time_correction/working_time_correction.json` — DocType, 14 fields, links Employee/User, perms HR Manager (create) + HR User (read) — a day's clock corrected by the HR manager, with its reason; the check-ins themselves are never changed.
- `hrms/hr/page/working_time/working_time.json` — Page `working-time`, roles HR Manager + HR User — the weeks and the balances of the working time (the team's week, a person's week and balance), drawn by `working_time.js` from `hr/working_time/views.py`.
- `hrms/hr/doctype/working_time_week/working_time_week.json` — DocType, 30 fields, links Employee/Labour Agreement/User, perms HR Manager + HR User (read) — one week of an employee as the working-time engine computed it, with the employer's approval of the hours over and its days of rest.
- `hrms/hr/working_time/templates/ch_construction_cn_2026_2031.json` — Template of a labour agreement (data): one line per rule, with the article and what the reading found.
- `hrms/hr/working_time/templates/ch_hairdressing_cct_2024_2027.json` — Template of a labour agreement (data): one line per rule, with the article and what the reading found.
- `hrms/hr/working_time/templates/ch_hotels_restaurants_ccnt_2017.json` — Template of a labour agreement (data): one line per rule, with the article and what the reading found.
- `hrms/hr/working_time/templates/ch_law_only.json` — Template of a labour agreement (data): one line per rule, with the article and what the reading found.
- `hrms/hr/doctype/job_applicant_answer/job_applicant_answer.json` — Child table, 2 fields — an applicant's answer to a question of the opening.
- `hrms/hr/doctype/job_applicant_document/job_applicant_document.json` — Child table, 5 fields — a document received with an application, typed by its upload field.
- `hrms/hr/doctype/job_applicant_review/job_applicant_review.json` — DocType, 19 fields, links Job Applicant/Job Opening, perms HR Manager + HR User — Nora's reading of one application (never a decision).
- `hrms/hr/doctype/job_opening_criterion/job_opening_criterion.json` — Child table, 5 fields — a criterion every application to the opening is read against.
- `hrms/hr/doctype/job_opening_document/job_opening_document.json` — Child table, 5 fields — a document the opening asks applicants for (one upload field each).
- `hrms/hr/doctype/job_opening_question/job_opening_question.json` — Child table, 4 fields — a question the opening asks applicants.
- `hrms/hr/onboarding_step/set_up_swiss_payroll/set_up_swiss_payroll.json` — Onboarding Step — last step of the HR module tour, sends to /app/swiss-payroll.
- `hrms/hr/workspace/leaves_and_attendance/leaves_and_attendance.json` — Workspace (child of HR) — merges upstream's `Leaves` and `Shift & Attendance`, both deleted below.
- `hrms/hr/workspace/recruitment_&_performance/recruitment_&_performance.json` — Workspace (child of HR) — merges upstream's `Recruitment` and `Performance`, both deleted below.
- `hrms/payroll/doctype/cross_border_telework_log/cross_border_telework_log.json` — DocType, submittable, 19 fields, links Company/Employee, perms HR Manager + HR User — days teleworked from abroad (FR/DE/IT frontier agreements), which decide where the salary is taxed.
- `hrms/payroll/doctype/swiss_lohnausweis_mapping/swiss_lohnausweis_mapping.json` — Child table, 3 fields, links Salary Component — maps a salary component onto a box of the Lohnausweis (salary certificate, Form 11).
- `hrms/payroll/doctype/swiss_payroll_chat_message/swiss_payroll_chat_message.json` — Child table, 6 fields — one message of the payroll assistant conversation.
- `hrms/payroll/doctype/swiss_payroll_chat_session/swiss_payroll_chat_session.json` — DocType, 13 fields, links Company/User/Swiss Payroll Chat Message — a payroll assistant conversation.
- `hrms/payroll/doctype/swiss_qst_tariff/swiss_qst_tariff.json` — DocType, 17 fields — an ESTV source-tax tariff (canton, letter, year).
- `hrms/payroll/doctype/swiss_qst_tariff_bracket/swiss_qst_tariff_bracket.json` — DocType, 12 fields, links Swiss QST Tariff — one income bracket of a tariff.
- `hrms/payroll/doctype/swiss_salary_certificate/swiss_salary_certificate.json` — DocType, submittable, 53 fields, links Company/Employee/Fiscal Year — the yearly Lohnausweis (Form 11).
- `hrms/payroll/doctype/swiss_social_insurance_config/swiss_social_insurance_config.json` — DocType, 71 fields, links Company/Account/Swiss Lohnausweis Mapping — the AVS/AC/LAA/LPP/IJM rates, ceilings and accounts of one company.
- `hrms/payroll/doctype/swiss_wage_type/swiss_wage_type.json` — DocType, 31 fields — the Swissdec wage-type catalog (code + which insurance bases the component feeds).
- `hrms/payroll/doctype/swissdec_declaration/swissdec_declaration.json` — DocType, 46 fields, links Company/Fiscal Year — a Swissdec transmission to the insurers/tax offices.
- `hrms/payroll/doctype/swissdec_declaration_employee/swissdec_declaration_employee.json` — Child table, 15 fields, links Employee — one employee line of a declaration.
- `hrms/payroll/doctype/swissdec_ema_notification/swissdec_ema_notification.json` — DocType, 34 fields, links Company/Employee — an arrival / change / departure notification (EMA) to the insurers.
- `hrms/payroll/doctype/swissdec_transmitter_settings/swissdec_transmitter_settings.json` — Single, 10 fields, perms HR Manager — the SwissDecTX gateway coordinates.
- `hrms/payroll/module_onboarding/swiss_payroll/swiss_payroll.json` — Module Onboarding — the 7-step Swiss payroll tour.
- `hrms/payroll/onboarding_step/add_your_first_swiss_employee/add_your_first_swiss_employee.json` — Onboarding Step of the Swiss payroll tour.
- `hrms/payroll/onboarding_step/assign_a_swiss_salary_structure/assign_a_swiss_salary_structure.json` — Onboarding Step of the Swiss payroll tour.
- `hrms/payroll/onboarding_step/configure_swiss_social_insurances/configure_swiss_social_insurances.json` — Onboarding Step of the Swiss payroll tour.
- `hrms/payroll/onboarding_step/create_a_swiss_salary_structure/create_a_swiss_salary_structure.json` — Onboarding Step of the Swiss payroll tour.
- `hrms/payroll/onboarding_step/import_swiss_source_tax_tariffs/import_swiss_source_tax_tariffs.json` — Onboarding Step of the Swiss payroll tour.
- `hrms/payroll/onboarding_step/review_swiss_wage_types/review_swiss_wage_types.json` — Onboarding Step of the Swiss payroll tour.
- `hrms/payroll/onboarding_step/run_your_first_swiss_payroll_cycle/run_your_first_swiss_payroll_cycle.json` — Onboarding Step of the Swiss payroll tour.
- `hrms/payroll/page/swiss_employee_wizard/swiss_employee_wizard.json` — Page (Payroll, HR Manager + HR User) — hire an employee with AVS number, permit and source tax.
- `hrms/payroll/page/swiss_payroll_cycle/swiss_payroll_cycle.json` — Page (Payroll, HR Manager + HR User) — the monthly payroll cycle.
- `hrms/payroll/page/swiss_payroll_setup/swiss_payroll_setup.json` — Page (Payroll, System Manager + HR Manager + HR User) — insurance setup and ESTV tariff import.
- `hrms/payroll/page/swiss_year_end/swiss_year_end.json` — Page (Payroll, HR Manager + HR User) — year-end closing (certificates, yearly declaration).
- `hrms/payroll/print_format/salary_certificate_swiss/salary_certificate_swiss.json` — Print Format (Jinja, standard) on Swiss Salary Certificate — the official Form 11 layout.
- `hrms/payroll/print_format/salary_slip_swiss/salary_slip_swiss.json` — Print Format (Jinja, standard) on Salary Slip — the Swiss pay slip; set as `default_print_format` on Salary Slip (see below).
- `hrms/hr/print_format/working_time_statement/working_time_statement.json` — Print Format (Jinja, standard) on Working Time Statement — the monthly statement of the hours on paper, in words (`statement_print_data`, lot T, neoffice-maintenance#2623).
- `hrms/payroll/workspace/swiss_payroll/swiss_payroll.json` — Workspace (child of HR) — the entry point of the Swiss payroll; upstream's `Payroll` workspace becomes its child (see below).
- `hrms/regional/switzerland/gateway/.env.example` — Sample environment of the SwissDecTX gateway (paths, API keys, timeout). Placeholders only, no secret.
- `hrms/regional/switzerland/test_data/annexe1_oracle.json` — Swissdec certification fixture: the expected values of annex 1, used as the oracle of the Swiss payroll tests.
- `hrms/regional/switzerland/xsd/pain.001.001.09.ch.03.xsd` — ISO 20022 pain.001 Swiss Implementation Guidelines schema — validates the salary payment file before it is sent to the bank.

### Committed build artifacts — mark the source, never the artifact

Upstream gitignores both SPA builds and lets every bench rebuild them. We un-ignore them
(see the `//// Neoffice` marker in `.gitignore`) and commit the output, because a 4 GB
client instance OOMs on vite; `.github/workflows/build-frontend.yml` builds in CI and
commits. **Never hand-edit a file below** — mark `frontend/index.html` or
`roster/index.html` instead, vite copies their comments verbatim into the output.

| artifact | files in the diff | built from |
|---|---|---|
| `hrms/public/frontend/assets/*` | 124 | `frontend/` (vite, `outDir: ../hrms/public/frontend`) |
| `hrms/public/frontend/index.html`, `sw.js`, `manifest.webmanifest`, `frappe-push-notification.js`, `favicon.png` | 5 | idem |
| `hrms/www/hrms.html` | 1 | `cp hrms/public/frontend/index.html` (`frontend/package.json`, `copy-html-entry`) |
| `hrms/public/roster/assets/*` | 41 | `roster/` (vite, `outDir: ../hrms/public/roster`) |
| `hrms/public/roster/index.html`, `favicon.png` | 2 | idem |
| `hrms/www/roster.html` | 1 | `cp hrms/public/roster/index.html` (`roster/package.json`, `copy-html-entry`) |

`hrms/public/frontend/index.html` is the one artifact left **unmarked**: it sits under
`/public/frontend/`, which `fork_markers.py` skips, and `verify` refuses any added line
in a skipped file. The build bot writes the marker into it at the next `yarn build`.

### Decisions worth recording

- **Empty `__init__.py` left unmarked** — 18 of them under `hrms/payroll/doctype/swiss_*/`,
  `hrms/payroll/page/*/` and `hrms/regional/switzerland/`. A marker in a zero-byte file
  says nothing a merge could use, and their parent folder already carries one. Four more
  (`swiss_wage_type`, `swiss_salary_certificate`, `swiss_lohnausweis_mapping`,
  `swissdec_transmitter_settings`) hold only the upstream copyright header and are
  likewise left alone.
- **No unreachable hunk.** Every changed hunk in a commentable file could take a marker
  on its own line or within the three lines above it. Two are worth knowing about:
  `frontend/src/App.vue` carries its marker as `////import …`, a bare JS line comment
  (the four slashes ARE the comment), and
  `hrms/hr/report/employee_hours_utilization_based_on_timesheet/…py` disables whole
  blocks inside `'''` strings, so the marker sits on the quote line.
- **Files identical to upstream except for whitespace or a final newline** —
  `frontend/src/views/Login.vue` lost its trailing newline in `9c61c153e`; the hunk git
  reports at the end of that file is that missing `\n`, not code. Take upstream's ending
  at the merge.
- **`hrms/translations/fr.csv` and `hrms/locale/*.po`** are skipped by the checker
  (translations follow the `/translate` pipeline, PO only) and are not part of this map.

### Cross-app couplings to check at a merge

- `frappe.neolog(...)` — used in
  `hrms/hr/report/employee_hours_utilization_based_on_timesheet/…py`. It exists **only**
  in our `frappe` fork (`frappe/__init__.py`, itself marked `#//// added function`).
  Against upstream frappe this file raises `AttributeError`.
- `Employee.employment_degrees` — a child table `hrms` does not ship; it comes from
  another Neoffice app. Same file, same block.

## Auto-marked (fork-markers workflow)

- `hrms/public/images/605_040_18N_Form_11.png` — added file, the official Swiss Form 11
  (Lohnausweis) overlay image used by the salary certificate print format (ce58cd002
  "feat(payroll): migrate official Swiss Form 11 print format from erpnextswiss")
- `hrms/public/images/icon-humain-ressource-gestion.jpg` — added file, the fork's HR app
  logo, referenced as `app_logo_url` in `hrms/hooks.py` (f395f38c4 "change logo")
- `hrms/public/roster/favicon.png` — added file, committed roster SPA build artifact
  (b322e8d6e "build(frontend): commit built frontend so instances pull, no rebuild on
  prod")
- `hrms/payroll/doctype/swiss_insurance_solution/swiss_insurance_solution.json` — new
  DocType (child table): LAA rate per business unit (occupational/non-occupational
  premium), LAAC/IJM rate per code and wage bracket, split by sex — replaces the single
  flat rate per insurance that used to apply to the whole salary (a33896d9f
  "feat(payroll): LAA / LAAC / IJM per insurance solution, LAA cap, Sex as M/F")
- `hrms/payroll/page/swiss_company_payroll_setup/swiss_company_payroll_setup.json` — added
  file, Page (Payroll, HR Manager + Accounts Manager + System Manager) — the company
  payroll setup wizard (canton/UID, person in charge, insurance rates, LPP share, 13th
  month, source tax, booking method, accounts, certificate header) (bd93e5035
  "feat(payroll): the Swiss salary certificate, delivered — and the onboarding asks the
  payroll choices")
- `hrms/payroll/onboarding_step/configure_the_company_payroll/configure_the_company_payroll.json`
  — added file, Onboarding Step of the Swiss payroll tour — points to
  `/app/swiss-company-payroll-setup`, first step of the Swiss Payroll onboarding
  (bd93e5035 "feat(payroll): the Swiss salary certificate, delivered — and the onboarding
  asks the payroll choices")
- `hrms/payroll/doctype/swiss_insurer_statement/swiss_insurer_statement.json` — added file,
  DocType, submittable — one Swiss Insurer Statement (advance, invoice, final statement,
  credit note), booked on submit by the company's booking method (33c32f217 "feat(payroll):
  the insurers' statements, booked by the company's method, and the yearly reconciliation of
  their accounts")
- `hrms/payroll/doctype/swiss_insurer_statement_line/swiss_insurer_statement_line.json` —
  added file, Child table — one line per insurance (AVS/AI/APG/AC, family allowances, LPP,
  accident, daily sickness, source tax) of a Swiss Insurer Statement (33c32f217 "feat(payroll):
  the insurers' statements, booked by the company's method, and the yearly reconciliation of
  their accounts")
- `hrms/payroll/report/swiss_social_insurance_reconciliation/swiss_social_insurance_reconciliation.json`
  — added file, Report — sets what the payroll owed, what it booked and what the statements
  settled side by side, account by account, for the Swiss Social Insurance Reconciliation
  (33c32f217 "feat(payroll): the insurers' statements, booked by the company's method, and the
  yearly reconciliation of their accounts")
- `hrms/payroll/doctype/swiss_payroll_accrual/swiss_payroll_accrual.json` — added file,
  DocType, submittable — a year-end payroll accrual booking the charges of a year still to
  be invoiced or paid against the accrued liabilities account, reversed on the first day of
  the next fiscal year (3fa9b5ff1 "feat(payroll): the source tax collection commission, one
  final statement per canton, and the year-end payroll accruals")
- `hrms/payroll/doctype/swiss_payroll_accrual_line/swiss_payroll_accrual_line.json` — added
  file, Child table — one charge line (account, amount, description) of a Swiss Payroll
  Accrual (3fa9b5ff1 "feat(payroll): the source tax collection commission, one final
  statement per canton, and the year-end payroll accruals")
- `hrms/payroll/doctype/swiss_extra_salary/swiss_extra_salary.json` — added file, Child
  table — one extra salary (13th/14th/15th), its share of a monthly salary and its
  payment schedule (monthly, annual, half-yearly, quarterly); the legacy 13th month mode
  becomes a row of this table (728c34b26 "feat(payroll): Swiss salary rules — 13th to
  15th salaries and their provision, vacation paid at the exit, flat-rate expenses,
  public holidays, one bank debit")
- `hrms/payroll/doctype/swiss_working_time_wage_type/swiss_working_time_wage_type.json` — added
  file, Child table — the wage type a company chose for one nature of what the working time
  pays (the hours over, the supplements of a time range, the hours over and the rest days
  left at the exit), with the source of its choice; a row of the Swiss Social Insurance
  Config (lot T, bridge to the payroll, neoffice-maintenance#2623)


### English msgids instead of French source strings (2026-10-04)

House rule: the source text of a translatable string is English; the French lives in the
catalogue and the French screen is unchanged. JSON and `.po` files cannot carry a comment, so
those edits are recorded here (the code edits are marked in place with `//// Neoffice`).

- `hrms/payroll/onboarding_step/import_swiss_source_tax_tariffs/import_swiss_source_tax_tariffs.json` — the step title lost its French word (`ESTV barèmes` → `ESTV`).
- `hrms/locale/fr.po` — the entry of that title renamed to the new English msgid, same French. (`hrms/translations/fr.csv` still carries the old msgid; `locale/*.po` wins and the CSV row is now inert.)


## Contracts — what upstream must not bring back (2026-11-18)

A marker explains a change; it does not stop the next upstream merge from undoing it, in another file or another form, with
no conflict. Each row below is a decision that a machine checks on every push (`scripts/fork_contracts.py` of
bvisible/neoffice-ci, run by the fork-markers workflow): `absent` = no matching file may contain the pattern, `present` =
every matching file must. A red run means upstream undid a decision: make the change again (marked), or, if the decision
itself has changed, edit the row and say why. Never delete a row to get green.

| Contract | Rule | Pattern | Why |
| --- | --- | --- | --- |
| `hrms/hr/doctype/shift_schedule_assignment/shift_schedule_assignment.py` | present | `anchor=_first_day_of_the_rotation\(doc\.name\)` | #2907: the nightly job resumes a rotation in its own rhythm; upstream counts its weeks again from the day after the last one written, so « Every 2 Weeks » worked two weeks in a row and moved by a week at each run. |
| `hrms/hr/doctype/shift_schedule_assignment/shift_schedule_assignment.py` | present | `get_weekday\(getdate\(add_days\(anchor or start_date, -1\)\)\)` | #2907: the same, where create_shifts counts the weeks: from the rotation's first day when it is given. |
| `hrms/api/__init__.py` | present | `companies = frappe\.get_list\("Company", fields=\["name", "default_currency"\]\)` | 2026-12-11, security port: `get_company_currencies` read every company for any signed-in user (a query builder with no right check). get_list applies the caller's rights; upstream fixed it on `develop` only. |
| `hrms/hr/doctype/expense_claim/expense_claim.py` | present | `def validate_employee_scope\(self\)` | 2026-12-11, security port (upstream `develop`, 46e2ca124): an employee with write access filed or edited an expense claim in the name of another employee. |
| `hrms/hr/doctype/interview/interview.py` | present | `frappe\.has_permission\("Interview", "read", interview, throw=True\)` | 2026-12-11, security port: the feedback and the skill ratings of any interview were readable by any signed-in user. |
| `hrms/hr/doctype/interview/interview.py` | present | `frappe\.has_permission\("Interview Type", "read", interview_type, throw=True\)` | 2026-12-11, security port: the interviewers and the expected skills of any round were readable by any signed-in user. (16: Interview Round is now Interview Type, and upstream carries the check.) |
| `hrms/hr/doctype/interview/interview.py` | present | `self\.check_permission\("write"\)` | 2026-12-11, security port: `reschedule_interview` emails the interviewers and the applicant, and any signed-in user could call it. |
| `hrms/hr/doctype/department_approver/department_approver.py` | present | `frappe\.has_permission\(filters\.get\("doctype"\) or "Employee", "write", throw=True\)` | 2026-12-25 (#4304): rights are checked on the form that asks for its approvers. |
| `hrms/overrides/employee_payment_entry.py` | present | `if not frappe\.has_permission\("Payment Entry", "create"\):` | 2026-12-25 (#4304): an accountant pays a gratuity or an encashment without reading it. |
| `hrms/hr/doctype/full_and_final_statement/full_and_final_statement.py` | present | `if not frappe\.has_permission\("Full and Final Statement", "write"\):` | 2026-12-25 (#4304): HR writes a final statement without reading the advances. |
| `hrms/payroll/doctype/payroll_entry/payroll_entry.py` | present | `if outside_the_net\(item\):` | 2026-12-26 (#4313): the employer contributions of a Swiss slip are not part of what the employee is owed. Upstream credits them like a deduction of the employee: the net payable of the salary entry was short by them. |
| `hrms/payroll/doctype/payroll_entry/payroll_entry.py` | present | `employer_contribution_entries\(self, self\.get_salary_components\("deductions"\)\)` | 2026-12-26 (#4313): the employer contributions of a Swiss slip are not part of what the employee is owed. Their charge is booked against the insurer's account in the same entry. |
| `hrms/payroll/doctype/payroll_entry/payroll_entry.py` | present | `if outside_the_net\(salary_detail\):` | 2026-12-26 (#4313): the employer contributions of a Swiss slip are not part of what the employee is owed. The bank entry pays the net of the slips, not the net less the employer's part. |
| `hrms/payroll/doctype/payroll_entry/payroll_entry.py` | present | `if payroll_payable_account_type and payroll_payable_account_type != "Payable":` | 2026-12-27: a payroll account without a type is accepted, as on Frappe 15. Upstream 16 asks for « Payable » and converts no account: a Swiss chart books its salaries through 1091, which has no type, and no payroll could be submitted. An account of any other type stays refused. |
| `frontend/src/views/Notifications.vue` | absent | `notifications\.setValue` | 2027-01-02: touching a notification in the phone app marks it as read. Upstream's version-16 writes it with frappe.client.set_value, which an employee may not (403). The method comes from its develop (327176886); both rows go once the version-16 we merge has it. |
| `hrms/api/__init__.py` | present | `\{"name": name, "to_user": frappe\.session\.user\}` | 2027-01-02: the server half of the row above: only the account a notification is addressed to marks it. |

## A rotation keeps its weeks when the nightly job writes the next days (2026-11-18)

- `hrms/hr/doctype/shift_schedule_assignment/shift_schedule_assignment.py` (marked in place): `create_shifts` takes the
  rotation's first day (`anchor`) and counts its weeks from it; `process_auto_shift_creation` passes it, read as the
  earliest shift assignment the rotation wrote, cancelled ones included. Upstream (`version-15` and `develop`) counts the
  weeks again from the day after the last one written, the end of a week of work: a rotation « Every 2 Weeks » from Tuesday
  to Saturday then worked weeks 12 and 13 in a row, and every week off after them (neoffice-maintenance#2907). Without
  `anchor`, as upstream. Test: `test_a_rotation_one_week_out_of_two_keeps_its_weeks_when_hr_writes_the_next_days` in
  neoffice_activity's `test_presence.py` (a rotation of the salon's planning, then two nights of the job).


## The payroll of a construction company of the canton of Vaud (2026-12-01)

Two real payslips of a Vaud construction company, made by its former payroll software, held lines our engine did not
compute (vault, HRMS-Suisse notes 51 and 52). What could not carry a comment:

- `hrms/payroll/doctype/swiss_additional_contribution/swiss_additional_contribution.json` — new child DocType of the
  Swiss Social Insurance Config: one contribution a branch, a canton or a fund adds to the federal ones (a branch fund's
  transition pension, a professional contribution, a canton's family benefits), with its components, rates, period,
  base, ceiling and people (`regional/switzerland/additional_contributions.py`).
- `hrms/payroll/doctype/swiss_social_insurance_config/swiss_social_insurance_config.json` — the section and table
  « Other Contributions » (`additional_contributions`), and the insurance solutions' label now names the LPP codes.
- `hrms/payroll/doctype/swiss_insurance_solution/swiss_insurance_solution.json` — the insurance « LPP »: a pension
  fund's plan by category, read by `payroll_hooks._update_lpp_plan` for an employee with an LPP code.
- `hrms/hr/working_time/templates/ch_construction_cn_2026_2031.json` — the rules `hourly_vacation_pay`,
  `hourly_vacation_pay_mode` (art. 31) and `daily_allowances` (art. 55), each with its article.
- `hrms/locale/fr.po` — the French of the new strings, added at the end of the file.

## HR changes the HR fields of a company, nothing else (2027-01-01)

ERPNext 16 gives HR Manager the right to write a Company (`534891aac4`), for its payroll fields; that right is on the whole record.

- `hrms/overrides/company_hr_fields.py`, `hrms/overrides/test_company_hr_fields.py` — added files: the permission hook of Company, what
  a screen of HR asks before it writes the company by itself, and their tests.
- `hrms/hooks.py` — Company gets that hook (`has_permission`) and its `onload`.
- `hrms/regional/switzerland/company_setup.py` — the payroll setup asks for the right on the HR fields.
- `hrms/public/js/erpnext/company.js` — the form draws the other fields read-only, and says why.
- `hrms/locale/{fr,de,it}.po`, `hrms/locale/main.pot` — two entries appended at the end.

Goes the day ERPNext gives HR a right on those fields alone.

## A document is « validé », never « soumis » (2027-01-01)

The button that makes a document final says « Valider » and its state « Validé »; upstream's French of the messages around them says
« soumettre », « soumis », « soumission ». No comment fits in a catalogue entry, so the change is written here.

- `hrms/locale/fr.po` — 63 entries say « valider », and name a salary slip « fiche de salaire » (one read « Slips Slips Soumis »). An
  interviewer's feedback and a tax exemption proof keep their words: they are sent, not made final.

At an upstream merge, keep ours when upstream changes the French of one of them.

## No certification trademark in what a user reads (2026-12-03, neoffice-maintenance#3755)

Swissdec is a registered name that only a certified vendor may use in what it shows. Labels, help texts,
messages and catalogues no longer carry it; DocType names, field names, modules and the XML namespace keep it.
`hrms/regional/switzerland/test_trademark_name.py` holds the rule: it fails on any new text that names it.

- `hrms/payroll/workspace/payroll/payroll.json` — the link "Swissdec Declaration" is labelled "ELM Declaration";
  the link to the transmitter settings is gone (nothing transmits).
- `hrms/locale/fr.po`, `hrms/locale/main.pot` — the entries whose source named it are replaced by the new sources.
- `hrms/locale/de.po`, `hrms/locale/it.po` — entries for the new sources, appended (German and Italian users
  read the English technical names before).
- `hrms/locale/en.po` — added file: neutral English titles for the four DocTypes.

Keep these at an upstream merge: upstream has none of these strings.

## The Swiss payroll's getting-started band, and its declaration form in Italian (2026-12-03, neoffice-maintenance#3759)

What a screen test found. The code is marked in place (`hrms/hooks.py`, `regional/switzerland/module_home.py`,
`ema_hooks.py`): every pill of the Swiss Payroll band opened `/app`, and the message of a new EMA notification showed
the stored event (« Eintritt ») instead of its translation. The catalogues cannot carry a comment:

- `hrms/locale/it.po` — the Italian of the salary declaration form (labels, help texts, option values, its table of
  employees) and of the workspace link « EMA Notifications », appended.
- `hrms/locale/de.po` — the German of that link, appended.
- `hrms/locale/fr.po` — the new-notification message says « Annonce EMA », the word of the screens.

## The Swiss payroll sends its declaration through a certified payroll (2026-12-06; no switch since 2026-12-15)

A declaration is transmitted by a certified payroll the hub relays to; the instance never holds that service's key.
The new module `hrms/regional/switzerland/odoo_relay.py` carries its own header; the hunks in
`hrms/payroll/doctype/swissdec_declaration/swissdec_declaration.py` and `.js` are marked in place. Both stay off
until the update has written the instance's credential: the site switch `swissdec_odoo_relay` was removed on
2026-12-15, the credential is the only gate. The catalogue cannot carry a comment:

- `hrms/locale/fr.po` — the French of the relay's messages and of the new send button, added at the end of the file.

Keep these at an upstream merge: upstream has none of these strings.

## Merge record — upstream version-15 v15.64.12, 2026-12-11

**Absorbed**: 57 upstream commits (v15.64.9 to v15.64.12: tax breakup of a partial month, advance recovery posted to the
advance account, unsent emails removed with a cancelled slip, shift attendance sorted by date, work from home counted as
present, an expense approver required when HR Settings asks for one). One conflict: `.github/workflows/assets.yml`; we keep
our `workflow_dispatch`-only trigger (marked), upstream's marketplace job stays in the file and is skipped here (its condition
reads the branch name `develop` or a `chore(release):` commit message). Python 3.11 is now required by the CI, as by our Frappe.

**Security ports (upstream `develop`, no v15 release carries them)**, each marked in place and held by a contract above:
`get_company_currencies` (companies of the caller only), the interview methods (`reschedule_interview` write right;
`get_feedback`, `get_skill_wise_average_rating`, `get_interviewers`, `get_expected_skill_set`, `get_interviewer_list` read right),
and the expense claim scope (`validate_employee_scope`: the claim of another employee needs a write role beyond Employee and
Employee Self Service, such as HR User, HR Manager or Expense Approver). Tests: `hrms/tests/test_neoffice_security_ports.py`.

**Compatibility shim (until erpnext is merged)**: upstream hrms 15.64.10 imports `get_mode_of_payment_account` from erpnext's
`sales_invoice`, a name erpnext has only since 15.126 (before, the same plain lookup is called `get_bank_cash_account`). On an
instance still running erpnext 15.125 the import of `expense_claim.py` failed and `bench migrate` took the Expense Claim DocType
for an orphan and deleted it (osiris, 2026-12-11; its data, custom fields and permissions stay, the next migrate re-creates the
DocType). `expense_claim.py` now falls back to the old name (marked, with its removal condition). **Merge erpnext before hrms**
whenever hrms is newer than 15.64.9.

**Not taken**: the rest of the permission series of `develop` (December 2026, about thirty commits: `get_doctype_fields`,
`get_workflow`, `get_expense_claim_types`, field masking, status changes, write and share checks of other documents), the
company match of `validate_employee_scope`, and `version-15-hotfix` beyond what `version-15` carries. Take them with the next
release of the v15 line.

**Migration**: none (no DocType, no patch). A restart is enough.

## Merge record — upstream version-15 v15.64.14, 2026-12-25

**Absorbed**: 43 upstream commits, the whole tag. Bank entry of a payroll run refused without a payment account, which the form
now asks for; retirement age as a number up to 100; monthly earned leave credited without rounding; shift location with 7
decimals; approved and rejected drafts listed in the team requests of the phone app; a shift checked before its neighbour is
extended in the roster; HTML-only replies cleaned in the daily work summary.

**Conflicts (3), all settled with upstream's code**: `hr/doctype/shift_location/shift_location.js`,
`public/js/erpnext/employee.js`, and `hr/page/team_updates/team_updates.py`, whose own right check replaces ours of the same day
(this line no longer has that page).

**Deviations retired**: our two workarounds of « No permission for HR Settings » on the Employee and Shift Location forms
(neoffice-maintenance#712). Upstream now reads the settings through `hrms.api.get_hr_settings`.

**Still ours**: the import fallback of `expense_claim.py` for erpnext < 15.126 (retired in our Frappe 16 line only). No new
import from erpnext in this range.

**Migration**: `HR Settings.retirement_age` changes from Data to Int; no patch.

## Merge record — upstream version-16 v16.62.0, 2026-12-25 (Frappe 16 line only)

**Absorbed**: 55 upstream commits, the whole tag. Employee Promotion revises the salary (current and revised base, CTC break-up,
draft Salary Structure Assignment, promotion letter by email); Payroll Entry asks for a missing payment account and the server
refuses a bank entry without one; the leave calendar follows the filters of the list; approved and rejected drafts in the team
requests; the CTC of an employee readable by HR and by the employee only (patch `restrict_employee_ctc`, permission level 1).

**Conflicts (4)**: `shift_location.js` and `public/js/erpnext/employee.js` take upstream's code; `test_shift_assignment_tool.py`
takes upstream's class-level companies and keeps our « Day Shift » fixture; `patches.txt` keeps upstream's patch above our block.

**Deviations retired**: the two workarounds of neoffice-maintenance#712 (as in the 15 line); the import fallback for
erpnext < 15.126 in `expense_claim.py` (this line requires erpnext 16.50); our copy of `SELF_SERVICE_ROLES`, back at upstream's
place.

**Added**: the User Type « Employee Self Service » (an employee without a desk) reads their own CTC like the Employee role
(`CTC_ROLE_PERMISSIONS` in `setup.py`; upstream forgets it, and the phone app read 0).
Test: `hrms/tests/test_an_employee_without_a_desk_reads_their_own_ctc.py`.

**Security ports, 2026-12-25 (#4304)**: this line has upstream's own right checks on the documents of an employee. Four of them
also accept the right to write the document that asks (a final statement, an expense claim, a payment) or the employee's own
file, because our roles give HR, the approvers and the accountants fewer read rights than upstream does; the approvers of a form
are read by whoever may write it. Marked in place, same lines as in version-15. Tests:
`hrms/tests/test_neoffice_security_ports.py`, played as an account of the portal, HR, an accountant and an employee.

**French**: `hrms/locale/fr.po` — nine more strings upstream leaves in English, added at the end of the file.

**Migration**: `hrms.patches.v16_0.restrict_employee_ctc`; `Salary Structure Assignment.employee_promotion` and the salary fields
of Employee Promotion.

## The French of the months, 2026-12-30

`hrms/locale/fr.po` — upstream says « Mai » for both « Mar » and « May ». Two reports of ERPNext (Sales Analytics, Stock Analytics)
use the translated month as the key of a column: March and May were added together and shown twice, and the total was too high. The
twelve abbreviations are changed in place (janv., févr., mars, avr., mai, juin, juil., août, sept., oct., nov., déc.). They must
stay different from one another: check them after each merge of upstream. Can go when upstream says « mars ».

## The public holidays of the company, canton by canton, 2026-12-30

Upstream keeps the public holidays in a Holiday List, one per year, filled by hand or by a library that knows countries. Ours are the
days observed in each canton (`regional/switzerland/public_holidays.py`), chosen on one page of the theme.

- `hrms/regional/switzerland/company_holidays.py`, `test_company_holidays.py` — added files: what the page « Working hours and public
  holidays » reads and writes of the holidays (the canton, the weekly rest, the days ticked, the days the company closes, those who
  follow another canton), as Holiday Lists and Holiday List Assignments, the only documents HRMS 16 reads.
- `hrms/regional/switzerland/public_holidays.py`, `setup.py` — our own files: the days observed in a part of a canton only, and the
  hidden field `ch_holiday_choices` of a Holiday List, which keeps what was chosen on the page.
- `hrms/locale/fr.po`, `hrms/locale/main.pot` — the new strings, added at the end of the files; the names of the cantons carry the
  context « Canton ».

## Merge record — upstream version-16 v16.62.1, 2026-12-30 (Frappe 16 line only)

**Absorbed**: 27 upstream commits, the whole tag. The limit of consecutive leaves no longer counts the application being edited;
an encashment of leaves reads the leave adjustments; the links of a push notification take the configured address of the site;
the CTC break-up reads the employer contributions of the salary slip; a document sent from the employee profile takes the desk's
current token; an employee on leave carries an amber palm on the organisation chart. Vite 6 builds the phone app and the roster.
No patch, no change of a DocType. The calculation of the components from the CTC came and was reverted in the same tag.

**Conflicts (1)**: `pwa_notification.py` takes upstream's configured address (`allow_header_override=False`) and keeps our icon.

**Deviations**: none added, none retired.
