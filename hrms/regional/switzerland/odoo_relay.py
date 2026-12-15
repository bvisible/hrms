# //// Neoffice — added file (no upstream equivalent): HRMS-side client of the hub's relay to the certified
# //// Odoo that transmits the Swissdec declarations (people and gross amounts up, computed lines and answers back).
# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# License: GNU General Public License v3. See license.txt

"""How an instance gets its salary declaration transmitted by the certified payroll the hub relays to.

The instance never talks to that payroll and never holds its key. It sends the hub the people of a month and their
gross amounts under their Swissdec wage type codes (odoo_wage_type_map), the hub puts them in the company that belongs to
this instance, the certified payroll recomputes the contributions with its own parameters, and the instance reads the lines
back: the declaration that leaves is the one THAT payroll computed, so a difference with our own payslip is shown, never
hidden.

Nothing here runs until the update has written this instance's credential (`instance_credential_swissdec_odoo`): the
credential is the only gate, there is no site switch any more (15.12.2026). A declaration leaves in the Swissdec TEST
mode unless the hub's owner allowed a real one for this instance.

A person is never pushed half-known: one whose data the certified payroll cannot be given faithfully (a wage type without a
Swissdec code, no AVS number, a foreigner without a permit, a source-tax person without a tariff or a municipality) is
listed as blocked, with the
page of the manual that says where it is filled in, and nothing leaves while anyone of any month is (`readiness`, run before
the first call).
"""

import re

import requests

import frappe
from frappe import _
from frappe.utils import cint, flt, get_last_day, getdate

from hrms.regional.switzerland.constants import ANNUAL_MODEL_CANTONS
from hrms.regional.switzerland.daily_allowances import FLAT_PER_DAY_CODES, regulation_approved
from hrms.regional.switzerland.insurance_solutions import SEX_FEMALE, SEX_MALE, normalize_sex
from hrms.regional.switzerland.odoo_employee_map import activity_fields
from hrms.regional.switzerland.odoo_wage_type_map import not_declared, translate_earnings
from hrms.regional.switzerland.payment_file import split_swiss_address
from hrms.regional.switzerland.source_tax import build_tariff_code, effective_tariff_code
from hrms.regional.switzerland.utils import get_company_payroll_config

CREDENTIAL_KEY = "instance_credential_swissdec_odoo"
HUB_URL_KEY = "swissdec_relay_url"
DEFAULT_HUB_URL = "https://neoservice.neoffice.me"
RELAY_PATH = "/api/method/neoffice_devops.api.swissdec_relay."
CREDENTIAL_HEADER = "X-Instance-Credential"
TRANSMISSION_PREFIX = "odoo:"
# A transmission id reads "odoo:<annual>", then "|<month>=<source tax>" for the month whose source tax left with it, then
# "|test" when it was a test: what a later declaration must know not to send the canton the same month twice.
PART_SEPARATOR = "|"
TEST_MARK = "test"
# The certified payroll's annual declaration carries AVS, LAA, IJM and the family allowances, never the source tax: that one
# leaves in its own report, month by month, with the monthly declaration of its month.
SOURCE_TAX_TYPE = "Monthly"
TIMEOUT_SEC = 300
# People per call to the hub: the certified payroll takes about 3.5 s a person (measured 07.12.2026), and the hub answers a
# request within 120 s; a company of 37 people in one call was cut off half-way.
PUSH_BATCH = 8
# Our difference with the certified payroll's net that is shown as a difference (rounding of one contribution is not one).
NET_TOLERANCE = 0.05

PERMIT_TO_CATEGORY = {
	"Permit C (Settlement)": "settled-C",
	"Permit B (Residence)": "annual-B",
	"Permit G (Cross-border)": "crossBorder-G",
	"Permit L (Short-term)": "shortTerm-L",
	"Permit F (Provisionally admitted)": "ProvisionallyAdmittedForeigners-F",
	"Permit N (Asylum seeker)": "asylumSeeker-N",
	"Permit S (Protection)": "needForProtection-S",
	"Permit Ci (Spouse of an international official)": "ResidentForeignNationalWithGainfulEmployment-Ci",
}
# The source-tax categories of a person who has no tariff code (Employee.ch_qst_predefined_category), as the certified
# payroll names them: the same codes.
PREDEFINED_TAX_SCALES = frozenset({"HEN", "HEY", "MEN", "MEY", "NON", "NOY", "SFN"})
# The tariff letters the certified payroll knows (its hr.version.l10n_ch_tax_scale, read on 2026-12-07): one it does not
# know would be refused after the push, so the person is stopped before it.
CERTIFIED_TAX_SCALES = frozenset("ABCDEFGHLMNPQRSTU")
# A municipality's number at the Federal Statistical Office (BFS/OFS): one to four digits.
MUNICIPALITY_NUMBER = re.compile(r"\d{1,4}")
SWISS = "Switzerland"
# The certified payroll adds pay of its own when the contract holds it (its rules HOLALW, PUBHOLALW, 13THMONTH, 14THMONTH),
# and a contract it creates holds 8.33 % of vacation and 4 % of public holiday pay, paid each month. Measured 07.12.2026:
# an hourly person sent with 4 200.- of hours came out with 4 717.85 of gross, declared and taxed at source on it. Our
# payslip pays these itself and sends them (1160, 1161, 1166, 1200, 1205), so the contract holds none.
NO_PAY_OF_ITS_OWN = {
	"l10n_ch_contractual_holidays_rate": 0,
	"l10n_ch_contractual_public_holidays_rate": 0,
	"l10n_ch_contractual_vacation_pay": False,
	"l10n_ch_thirteen_month": False,
	"l10n_ch_14th_month": False,
}
MARITAL_STATUS = {"Single": "single", "Married": "married", "Divorced": "divorced", "Widowed": "widower"}

# The public manual (wiki of the hub): where a person is shown how to give an employee what the certified payroll needs.
MANUAL = "https://wiki.neoffice.ch/wiki/rh/"
MANUAL_DECLARATION = MANUAL + "declaration-de-salaire-elm"
BLOCKER_HELP = {
	"avs": "configuration-employe#section-swiss-payroll",
	"birth": "configuration-employe#1-la-personne",
	"gender": "configuration-employe#1-la-personne",
	"address": "configuration-employe#1-la-personne",
	"nationality": "configuration-employe#section-swiss-payroll",
	"canton": "configuration-employe#section-swiss-payroll",
	"permit": "configuration-employe#section-swiss-payroll",
	"source_tax_tariff": "configuration-employe#section-impôt-à-la-source",
	"source_tax_municipality": "configuration-employe#section-impôt-à-la-source",
	"wage_type": "catalogue-rubriques#créer-un-composant-depuis-une-rubrique",
}


# --- the credential and the call ---------------------------------------------------------------------------------


def _credential() -> str:
	value = frappe.conf.get(CREDENTIAL_KEY)
	return value.strip() if isinstance(value, str) else ""


def relay_enabled() -> bool:
	"""True when the update gave this instance its credential for the hub's relay: the only gate."""
	# //// Neoffice — the site switch `swissdec_odoo_relay` is gone (15.12.2026): the credential the update writes
	# //// is the only gate, so an instance the hub does not serve has no credential and no relay, exactly as with
	# //// the switch on.
	return bool(_credential())


def _hub_url() -> str:
	url = str(frappe.conf.get(HUB_URL_KEY) or DEFAULT_HUB_URL).strip().rstrip("/")
	if not url.startswith("https://"):
		frappe.throw(_("The hub's address must be an https address"))
	return url


def _hub_message(response) -> str:
	"""What the hub said, as text: a Frappe error carries its messages in `_server_messages`."""
	try:
		body = response.json()
	except ValueError:
		return str(response.status_code)
	messages = []
	for raw in frappe.parse_json(body.get("_server_messages") or "[]"):
		try:
			messages.append(frappe.parse_json(raw).get("message") or "")
		except Exception:  # - a message that is not JSON is shown as it is
			messages.append(str(raw))
	text = " ".join(m for m in messages if m) or str(body.get("exception") or response.status_code)
	return frappe.utils.strip_html_tags(text)[:300]


def _language() -> str:
	"""The language of this request's sentences (the user's, or the site's in a job)."""
	return str(getattr(frappe.local, "lang", None) or "en")


def call_relay(method: str, payload: dict | None = None):
	"""One call to the hub's relay; the answer's `message`. The credential goes in the header and nowhere else."""
	if not relay_enabled():
		frappe.throw(_("The certified payroll relay is not switched on for this instance"))
	try:
		response = requests.post(
			f"{_hub_url()}{RELAY_PATH}{method}",
			json=payload or {},
			# The hub says its refusals in the language asked here (Frappe reads Accept-Language for a guest): the one this
			# request's own sentences are said in, so a French sentence that quotes the hub does not end in English.
			headers={CREDENTIAL_HEADER: _credential(), "Accept-Language": _language()},
			timeout=TIMEOUT_SEC,
		)
	except requests.RequestException:
		frappe.throw(_("The hub could not be reached. Nothing was sent to the certified payroll."))
	if response.status_code == 401:
		frappe.throw(
			_(
				"The hub does not serve this instance's declarations yet: ask Neoservice to switch the relay on for it. ({0})"
			).format(_hub_message(response))
		)
	if response.status_code == 403:
		# A refusal of what was asked (a real send not allowed, no company yet): the hub says which, and nothing else is
		# implied; only a credential it does not know (401) means the relay does not serve this instance.
		frappe.throw(_("The hub refused: {0}").format(_hub_message(response)))
	if response.status_code >= 400:
		frappe.throw(_("The certified payroll answered: {0}").format(_hub_message(response)))
	return response.json().get("message")


# --- what we send ---------------------------------------------------------------------------------------------------------


def month_bounds(year: int, month: int):
	first = getdate(f"{int(year)}-{int(month):02d}-01")
	return first, get_last_day(first)


def earnings_of_month(employee: str, company: str, start, end) -> list:
	"""[{"code", "amount", "component"}] of the earnings of the submitted slips of the month, by Swissdec wage type code.

	The code is the one of the Salary Component's Swiss Wage Type: a component without one comes back with an empty code,
	and the caller blocks the person (an amount the certified payroll is not told the type of cannot be declared).
	"""
	rows = frappe.db.sql(
		"""SELECT sd.salary_component AS component, sc.ch_wage_type_code AS code, SUM(sd.amount) AS amount
		FROM `tabSalary Detail` sd
		JOIN `tabSalary Slip` ss ON ss.name = sd.parent
		JOIN `tabSalary Component` sc ON sc.name = sd.salary_component
		WHERE ss.employee = %s AND ss.company = %s AND ss.docstatus = 1
			AND ss.start_date >= %s AND ss.end_date <= %s AND sd.parentfield = 'earnings'
		GROUP BY sd.salary_component, sc.ch_wage_type_code""",
		(employee, company, start, end),
		as_dict=True,
	)
	return [{"code": row.code or "", "amount": flt(row.amount), "component": row.component} for row in rows]


def _contract_of(employee_doc, wage: float, period_start) -> dict:
	"""The contract (and identity) fields of the person, in the certified payroll's names."""
	address = split_swiss_address(employee_doc.get("permanent_address"))
	canton = employee_doc.get("ch_fiscal_canton") or ""
	permit = employee_doc.get("ch_permit_type") or ""
	entry = employee_doc.get("ch_entry_date") or employee_doc.get("date_of_joining")
	exit_date = employee_doc.get("ch_exit_date") or employee_doc.get("relieving_date")
	cross_border = _is_cross_border(employee_doc)
	contract = {
		"wage": flt(wage),
		"wage_type": "monthly",
		"contract_date_start": str(getdate(entry)) if entry else str(period_start),
		"private_street": " ".join(part for part in (address["street"], address["building"]) if part),
		"private_zip": address["pincode"],
		"private_city": address["city"],
		"l10n_ch_canton": "EX" if cross_border else canton,
		**activity_fields(employee_doc),
		**NO_PAY_OF_ITS_OWN,
	}
	if exit_date:
		contract["contract_date_end"] = str(getdate(exit_date))
	if permit in PERMIT_TO_CATEGORY:
		contract["l10n_ch_residence_category"] = PERMIT_TO_CATEGORY[permit]
	if cross_border:
		contract["l10n_ch_cross_border_commuter"] = True
		start = employee_doc.get("ch_cross_border_start_date")
		if start:
			contract["l10n_ch_cross_border_start"] = str(getdate(start))
	contract.update(_source_tax_fields(employee_doc, cross_border, period_start))
	return {key: value for key, value in contract.items() if value not in (None, "")}


def _is_cross_border(employee_doc) -> bool:
	return employee_doc.get("ch_permit_type") == "Permit G (Cross-border)" or bool(
		cint(employee_doc.get("ch_is_cross_border"))
	)


def _source_tax_fields(employee_doc, cross_border: bool, reference_date) -> dict:
	"""The person's source-tax situation, in the fields the certified payroll computes and declares it with.

	The fields are the ones the source-tax bench sets in that payroll (RAG-rh-suisse odoo_bench_is.py), where both engines
	withheld the same amount. A person not subject says so: the contract may hold the situation of an earlier month. The
	letter, children and church make the tariff code; a person without one is declared under their predefined category.
	The model follows the canton of taxation, as our own computation does (yearly in FR, GE, TI, VD, VS). A resident is
	declared under the municipality they live in; a cross-border commuter under the workplace the hub attaches.

	The code is the one our own payslip uses (effective_tariff_code): a canton publishes one church variant only (GE, NE,
	TI, VD, VS "...N", JU "...Y"), and the certified payroll refuses a code the canton does not publish (07.12.2026: a
	church member of Lausanne on B2Y, refused; our payslip withheld on B2N)."""
	if not cint(employee_doc.get("ch_qst_subject")):
		return {"l10n_ch_has_withholding_tax": False}
	canton = employee_doc.get("ch_qst_taxation_canton") or employee_doc.get("ch_fiscal_canton") or ""
	children = max(0, min(9, cint(employee_doc.get("ch_qst_num_children"))))
	church = bool(cint(employee_doc.get("ch_qst_church_tax")))
	fields = {
		"l10n_ch_has_withholding_tax": True,
		"l10n_ch_is_model": "yearly" if canton in ANNUAL_MODEL_CANTONS else "monthly",
		"children": children,
	}
	predefined = employee_doc.get("ch_qst_predefined_category") or ""
	if predefined in PREDEFINED_TAX_SCALES:
		fields["l10n_ch_tax_scale_type"] = "CategoryPredefined"
		fields["l10n_ch_pre_defined_tax_scale"] = predefined
	else:
		letter = employee_doc.get("ch_qst_tariff_letter") or ""
		fields["l10n_ch_tax_scale_type"] = "TaxAtSourceCode"
		fields["l10n_ch_tax_scale"] = letter
		if letter and canton:
			code = effective_tariff_code(canton, build_tariff_code(letter, children, church), reference_date)
			church = code.endswith("Y")
	fields["l10n_ch_church_tax"] = church
	if not cross_border:
		fields["l10n_ch_municipality"] = (employee_doc.get("ch_qst_municipality") or "").strip()
	return fields


def _blocking(code: str, reason: str, ours: bool = False, components=()) -> dict:
	"""A reason a person cannot go, with the page of the manual that says where it is filled in.

	`ours`: nothing the customer can fill in removes it, Neoservice has to (the window says so instead of a link)."""
	page = BLOCKER_HELP.get(code)
	return {
		"code": code,
		"reason": reason,
		"help": MANUAL + page if page and not ours else "",
		"ours": ours,
		"components": list(components),
	}


def _blocker(employee_doc, earnings: list, company_config=None) -> dict | None:
	"""Why this person cannot be given to the certified payroll faithfully yet; None when they can.

	`company_config`: the company's Swiss configuration (get_company_payroll_config), which says whether its expense
	regulation is approved by its canton."""
	if not (employee_doc.get("ch_avs_number") or "").strip():
		return _blocking("avs", _("No AVS number"))
	if not employee_doc.get("date_of_birth"):
		return _blocking("birth", _("No date of birth"))
	if normalize_sex(employee_doc.get("gender")) not in (SEX_MALE, SEX_FEMALE):
		return _blocking("gender", _("No recognised gender"))
	if not employee_doc.get("permanent_address"):
		return _blocking("address", _("No private address"))
	if not employee_doc.get("ch_nationality"):
		return _blocking("nationality", _("No nationality"))
	if not employee_doc.get("ch_fiscal_canton"):
		return _blocking("canton", _("No canton"))
	# A foreigner is declared with their residence category: without one the certified payroll refuses the whole
	# declaration, after every month was pushed.
	if (
		employee_doc.get("ch_nationality") != SWISS
		and employee_doc.get("ch_permit_type") not in PERMIT_TO_CATEGORY
	):
		return _blocking("permit", _("No residence permit"))
	missing = sorted({row["component"] for row in earnings if not row["code"]})
	if missing:
		return _blocking(
			"wage_type",
			_("Earnings without a Swiss wage type: {0}").format(", ".join(missing)),
			components=missing,
		)
	# A wage the certified payroll does not declare would leave the declaration accepted and short of it
	# (odoo_wage_type_map.NOT_DECLARED): the vacation and public holiday pay of a person paid by the hour.
	left_out = not_declared(earnings)
	if left_out:
		return _blocking(
			"wage_type_not_declared",
			_(
				"The certified payroll does not declare these wage types: {0}. Neoservice declares this person"
			).format(", ".join(left_out)),
			ours=True,
			components=sorted({row["component"] for row in earnings if row["code"] in left_out}),
		)
	if cint(employee_doc.get("ch_qst_subject")):
		return _source_tax_blocker(employee_doc) or _allowances_blocker(earnings, company_config)
	return None


def _allowances_blocker(earnings: list, company_config) -> dict | None:
	"""A person taxed at source paid allowances per day (6003 lunch, 6004 site) that are in our source tax base, because
	the company's expense regulation is not approved by its canton (daily_allowances.regulation_approved): the certified
	payroll has no input for them and would withhold the source tax on less than ours, accepted and wrong."""
	paid = sorted(
		{
			row["component"]
			for row in earnings
			if str(row["code"]) in FLAT_PER_DAY_CODES and round(flt(row["amount"]), 2)
		}
	)
	if not paid or regulation_approved(company_config):
		return None
	return _blocking(
		"source_tax_allowances",
		_(
			"Allowances per day in the source tax base, which the certified payroll does not take: Neoservice declares this person"
		),
		ours=True,
		components=paid,
	)


def _source_tax_blocker(employee_doc) -> dict | None:
	"""Why a person subject to source tax cannot be declared faithfully yet: a source-tax person declared under the wrong
	tariff or municipality is accepted, and wrong."""
	if (employee_doc.get("ch_qst_predefined_category") or "") not in PREDEFINED_TAX_SCALES:
		letter = employee_doc.get("ch_qst_tariff_letter") or ""
		if not letter:
			return _blocking("source_tax_tariff", _("Subject to source tax, without a tariff letter"))
		if letter not in CERTIFIED_TAX_SCALES:
			return _blocking(
				"source_tax_tariff",
				_(
					"The certified payroll has no source-tax tariff {0}: Neoservice declares this person"
				).format(letter),
				ours=True,
			)
	if not _is_cross_border(employee_doc) and not MUNICIPALITY_NUMBER.fullmatch(
		(employee_doc.get("ch_qst_municipality") or "").strip()
	):
		return _blocking(
			"source_tax_municipality",
			_("Subject to source tax, without the BFS number of the municipality they live in"),
		)
	return None


def _base_wage(employee: str, company: str, on_date, fallback: float) -> float:
	"""The base of the salary structure assignment in force, else the month's gross."""
	base = frappe.db.get_value(
		"Salary Structure Assignment",
		{"employee": employee, "company": company, "docstatus": 1, "from_date": ["<=", on_date]},
		"base",
		order_by="from_date desc",
	)
	return flt(base) or flt(fallback)


def build_people(company: str, year: int, month: int):
	"""(people, blocked, nets): the people of the month for the relay, those that cannot go, and our net by AVS number."""
	start, end = month_bounds(year, month)
	slips = frappe.get_all(
		"Salary Slip",
		filters={"company": company, "docstatus": 1, "start_date": [">=", start], "end_date": ["<=", end]},
		fields=["employee", "net_pay"],
	)
	net_by_employee = {}
	for slip in slips:
		net_by_employee[slip.employee] = net_by_employee.get(slip.employee, 0.0) + flt(slip.net_pay)

	people, blocked, nets = [], [], {}
	company_config = get_company_payroll_config(company)
	for employee, net in sorted(net_by_employee.items()):
		employee_doc = frappe.get_doc("Employee", employee)
		earnings = earnings_of_month(employee, company, start, end)
		blocker = _blocker(employee_doc, earnings, company_config)
		if blocker:
			blocked.append({"employee": employee, "employee_name": employee_doc.employee_name, **blocker})
			continue
		translated = translate_earnings(earnings, strict=False)
		if not translated["inputs"]:
			blocked.append(
				{
					"employee": employee,
					"employee_name": employee_doc.employee_name,
					**_blocking("nothing", _("Nothing to declare")),
				}
			)
			continue
		gross = sum(row["amount"] for row in earnings)
		avs = employee_doc.ch_avs_number.strip()
		country = frappe.db.get_value("Country", employee_doc.ch_nationality, "code") or ""
		marital = MARITAL_STATUS.get(employee_doc.get("marital_status") or "")
		person = {
			"avs_number": avs,
			"employee": {
				"name": employee_doc.employee_name,
				"birthday": str(getdate(employee_doc.date_of_birth)),
				"sex": normalize_sex(employee_doc.gender),
				**({"marital": marital} if marital else {}),
			},
			"nationality": country.upper(),
			"residence_country": (employee_doc.get("ch_residence_country") or "CH")[:2].upper(),
			"contract": _contract_of(employee_doc, _base_wage(employee, company, end, gross), start),
			"inputs": [{"code": row["code"], "amount": row["amount"]} for row in translated["inputs"]],
		}
		person["_employee"] = employee  # stays on this side: stripped before the call
		people.append(person)
		nets[avs] = round(net, 2)
	return people, blocked, nets


# --- what we do with it ---------------------------------------------------------------------------------------------------


def push_month(company: str, year: int, month: int) -> dict:
	"""Put the people and amounts of one month in the certified payroll; compare each net with ours.

	Returns {"period", "pushed": [...], "closed": [...], "failed": [...], "blocked": [...], "source_taxed"}: `closed` are
	people whose payslip of that month the certified payroll already holds and validated (pushed by an earlier run: never
	rebuilt), `failed` those it refused, `blocked` those that were not sent at all, `source_taxed` how many of the people
	sent are taxed at source (the month has a source-tax report to declare when there is one).
	"""
	people, blocked, nets = build_people(company, year, month)
	period = f"{int(year)}-{int(month):02d}"
	answer = {
		"period": period,
		"pushed": [],
		"closed": [],
		"failed": [],
		"blocked": blocked,
		"source_taxed": sum(
			1 for person in people if (person.get("contract") or {}).get("l10n_ch_has_withholding_tax")
		),
	}
	if not people:
		return answer
	employee_of = {person["avs_number"]: person.pop("_employee") for person in people}
	results = []
	for first in range(0, len(people), PUSH_BATCH):
		reply = call_relay(
			"push_payroll", {"period": period, "people": people[first : first + PUSH_BATCH], "validate": 1}
		)
		results += reply["results"]
	for result in results:
		avs = result.get("avs_number")
		label = {"avs_number": avs, "employee": employee_of.get(avs)}
		if result.get("ok"):
			odoo_net = next((line["total"] for line in result["lines"] if line["code"] == "NET"), None)
			our_net = nets.get(avs)
			difference = None if odoo_net is None or our_net is None else round(odoo_net - our_net, 2)
			answer["pushed"].append(
				{
					**label,
					"our_net": our_net,
					"certified_net": odoo_net,
					"difference": difference,
					"differs": difference is None or abs(difference) > NET_TOLERANCE,
					"lines": result["lines"],
				}
			)
		elif result.get("closed"):
			answer["closed"].append(label)
		else:
			answer["failed"].append({**label, "reason": result.get("reason")})
	return answer


def months_of(declaration_type: str, year: int, declaration_month: int | None) -> list:
	"""The months a declaration covers: the whole year up to its last month (the annual declaration holds them all)."""
	last = 12 if declaration_type == "Year-End" else cint(declaration_month) or 12
	return list(range(1, min(last, 12) + 1))


def months_with_slips(company: str, year: int, declaration_type: str, declaration_month) -> list:
	"""The months of the declaration that hold a submitted salary slip of the company."""
	months = []
	for month in months_of(declaration_type, year, declaration_month):
		start, end = month_bounds(year, month)
		if frappe.db.exists(
			"Salary Slip",
			{"company": company, "docstatus": 1, "start_date": [">=", start], "end_date": ["<=", end]},
		):
			months.append(month)
	return months


def readiness(company: str, year: int, declaration_type: str, declaration_month, months=None) -> dict:
	"""Who of the declaration's months cannot be given to the certified payroll yet. Reads this instance only: no call.

	{"blocked": [{"employee", "employee_name", "period", "code", "reason", "help", "ours", "components"}],
	"people": the people ready, "manual": the manual's page of the declaration}. A person is listed once per month."""
	if months is None:
		months = months_with_slips(company, year, declaration_type, declaration_month)
	blocked, ready = [], set()
	for month in months:
		people, month_blocked, _nets = build_people(company, year, month)
		period = f"{int(year)}-{int(month):02d}"
		blocked += [{**row, "period": period} for row in month_blocked]
		ready.update(person["_employee"] for person in people)
	ready -= {row["employee"] for row in blocked}
	return {"blocked": blocked, "people": len(ready), "manual": MANUAL_DECLARATION}


def check_before_sending(company: str, year: int, declaration_type: str, declaration_month) -> dict:
	"""What a send checks before anything leaves, alone and on this instance: a declaration whose months hold no submitted
	slip is refused, else `readiness` of those months says who cannot go yet."""
	with_slips = months_with_slips(company, year, declaration_type, declaration_month)
	if not with_slips:
		frappe.throw(
			_("No submitted salary slip in the months of this declaration: there is nothing to send")
		)
	return readiness(company, year, declaration_type, declaration_month, months=with_slips)


def transmit_through_relay(
	company: str,
	year: int,
	declaration_type: str,
	declaration_month,
	test: bool = True,
	source_tax: bool = False,
	declared_months=frozenset(),
) -> dict:
	"""Check every month, push them, then declare; the fields to store on the Swissdec Declaration.

	Nothing leaves while a person of any month is blocked: {"sent": False, "blocked": [...]} says who and why, and the form
	shows it. Nothing is declared while the certified payroll refused somebody either: a declaration sent without somebody
	is wrong in a way nobody sees until the institution does.

	`source_tax` (the declaration's « Source Tax (QST) »): a monthly declaration then also declares the source tax of its
	month, when somebody of that month is taxed at source and no earlier declaration already sent it (`declared_months`,
	from `declared_source_tax_months`). An annual one sends no month of source tax, which the canton receives month by
	month: it names the months that never left, so that their monthly declaration is made, and never sends one twice.
	"""
	months = months_of(declaration_type, year, declaration_month)
	check = check_before_sending(company, year, declaration_type, declaration_month)
	if check["blocked"]:
		return {"sent": False, **check}
	with_slips = months_with_slips(company, year, declaration_type, declaration_month)

	log, refused, source_taxed = [], [], {}
	for month in with_slips:
		pushed = push_month(company, year, month)
		source_taxed[month] = pushed.get("source_taxed") or 0
		log.append(
			f"{pushed['period']}: {len(pushed['pushed'])} pushed, {len(pushed['closed'])} already there, "
			f"{len(pushed['failed'])} refused, {len(pushed['blocked'])} blocked"
		)
		# Somebody whose record changed since the check is blocked here: listed like the others.
		refused += [{**row, "period": pushed["period"]} for row in pushed["blocked"]]
		refused += [
			{
				"employee": row["employee"],
				"employee_name": frappe.db.get_value("Employee", row["employee"], "employee_name")
				or row["employee"],
				"period": pushed["period"],
				**_blocking("refused", row.get("reason") or _("The certified payroll refused this person")),
			}
			for row in pushed["failed"]
		]
		log += [
			f"  {pushed['period']} {row['employee']}: our net {row['our_net']}, certified net {row['certified_net']} "
			f"(difference {row['difference']})"
			for row in pushed["pushed"]
			if row["differs"]
		]
	if refused:
		return {"sent": False, "blocked": refused, "people": check["people"], "manual": MANUAL_DECLARATION}
	sent = call_relay("declare", {"year": int(year), "month": months[-1], "test": 1 if test else 0})
	if not sent.get("sent"):
		frappe.throw(
			_("The certified payroll did not send the declaration: {0}").format(
				frappe.utils.escape_html(str(sent.get("warnings") or ""))
			)
		)
	log.append(f"declared up to month {months[-1]} ({'test' if test else 'real'}): report {sent['report']}")
	parts = [f"{TRANSMISSION_PREFIX}{sent['declaration']}"]
	# The name of the certification label is not shown to a user (test_trademark_name).
	messages = [_("Sent as a test") if test else _("Sent to the institutions")]
	taxed_months = sorted(month for month, count in source_taxed.items() if count)
	if source_tax and declaration_type == SOURCE_TAX_TYPE and months[-1] in taxed_months:
		month = months[-1]
		if month in declared_months:
			log.append(
				f"source tax {month:02d}/{int(year)}: already sent by an earlier declaration, not sent again"
			)
		else:
			part, note = _declare_source_tax(int(year), month, test, log)
			if part:
				parts.append(part)
			if note:
				messages.append(note)
	elif source_tax and declaration_type != SOURCE_TAX_TYPE:
		missing = [month for month in taxed_months if month not in declared_months]
		if missing:
			log.append(f"source tax not declared for the months {', '.join(str(m) for m in missing)}")
			messages.append(
				_(
					"The annual declaration does not carry the source tax, which leaves with the monthly declaration of each month. Not declared yet: {0}"
				).format(", ".join(f"{month:02d}/{int(year)}" for month in missing))
			)
	if test:
		parts.append(TEST_MARK)
	return {
		"sent": True,
		"transmission_id": PART_SEPARATOR.join(parts),
		"final_status": "Transmitted",
		"response_status": "Transmitted",
		"response_message": "\n".join(messages),
		"transmission_log": "\n".join(log),
	}


def _declare_source_tax(year: int, month: int, test: bool, log: list) -> tuple:
	"""(the transmission part "<month>=<declaration>" or None, a sentence for the person or None).

	The annual declaration already left when this runs: a refusal here is said and logged, never raised, or the id of what
	left would be lost with the error.
	"""
	period = f"{month:02d}/{year}"
	messages = getattr(frappe.local, "message_log", None)
	before = len(messages) if messages is not None else 0
	try:
		sent = call_relay("declare_source_tax", {"year": year, "month": month, "test": 1 if test else 0})
	except Exception as refusal:  # - any refusal: the annual declaration that left must keep its id
		if messages is not None:
			del messages[
				before:
			]  # said below, as the outcome of this part, not as an error of the whole send
		reason = frappe.utils.strip_html_tags(str(refusal))[:300]
		log.append(f"source tax {period}: not sent ({reason})")
		return None, _("The source tax of {0} did not leave: {1}").format(period, reason)
	if not sent.get("sent"):
		reason = str(sent.get("warnings") or "")[:300]
		log.append(f"source tax {period}: not sent ({reason})")
		return None, _("The source tax of {0} did not leave: {1}").format(period, reason)
	log.append(f"source tax {period} declared ({'test' if test else 'real'}): report {sent['report']}")
	return f"{month}={sent['declaration']}", None


def parse_transmission(transmission_id) -> dict:
	"""{"annual": id, "source_tax": {month: id}, "test": bool} of a transmission id the relay made."""
	parts = str(transmission_id)[len(TRANSMISSION_PREFIX) :].split(PART_SEPARATOR)
	source_tax = {}
	for part in parts[1:]:
		month, _sep, declaration = part.partition("=")
		if declaration:
			source_tax[int(month)] = int(declaration)
	return {"annual": int(parts[0]), "source_tax": source_tax, "test": TEST_MARK in parts[1:]}


def declared_source_tax_months(company: str, fiscal_year: str, test: bool, exclude: str | None = None) -> set:
	"""The months whose source tax an earlier declaration of the company and year sent through the relay, in this mode.

	The canton must not receive the same month twice. A test counts for the tests only. A declaration marked rejected
	counts for the months whose own source-tax report was not refused: the rejection may come from another institution.
	"""
	months = set()
	rows = frappe.get_all(
		"Swissdec Declaration",
		filters={
			"company": company,
			"fiscal_year": fiscal_year,
			"name": ["!=", exclude or ""],
			"status": ["in", ["Transmitted", "Accepted", "Rejected"]],
			"transmission_id": ["like", f"{TRANSMISSION_PREFIX}%"],
		},
		fields=["transmission_id", "status"],
	)
	for row in rows:
		parsed = parse_transmission(row.transmission_id)
		if parsed["test"] != bool(test):
			continue
		for month, declaration in parsed["source_tax"].items():
			if row.status != "Rejected" or _part_status(declaration)["status"] != "Rejected":
				months.add(month)
	return months


def _part_status(declaration: int) -> dict:
	"""{"status", "swissdec_id", "lines"} of one declaration the certified payroll sent (annual or source tax)."""
	state = call_relay("declaration_status", {"declaration": int(declaration)})
	results = state.get("results") or []
	lines = [
		f"{row.get('domain')}: {row.get('code') or row.get('result_state')} {row.get('message') or ''}".strip()
		for row in results
	]
	if state.get("state") != "finished" or not results:
		status = "Transmitted"
	elif any(row.get("general_state") == "Error" or row.get("code") == "NOT_accepted" for row in results):
		status = "Rejected"
	else:
		status = "Accepted"
	return {"status": status, "swissdec_id": state.get("swissdec_id"), "lines": lines}


def check_relay_status(transmission_id: str) -> dict:
	"""{"status": "Accepted" | "Rejected" | "Transmitted", "declaration_id", "message"} from what each institution answered.

	A transmission holds the annual declaration and, for a monthly one, the source tax of its month: it is accepted when
	every part is, rejected as soon as one institution refuses, and still transmitted while a part is running.
	"""
	parsed = parse_transmission(transmission_id)
	annual = _part_status(parsed["annual"])
	parts = [annual] + [_part_status(declaration) for declaration in parsed["source_tax"].values()]
	statuses = {part["status"] for part in parts}
	lines = [line for part in parts for line in part["lines"]]
	if "Rejected" in statuses:
		status = "Rejected"
	elif "Transmitted" in statuses:
		return {
			"status": "Transmitted",
			"declaration_id": annual["swissdec_id"],
			"message": _("Still processing"),
		}
	else:
		status = "Accepted"
	return {
		"status": status,
		"declaration_id": annual["swissdec_id"],
		"message": "\n".join(lines)[:1000],
		"output": "\n".join(lines),
	}


def is_relay_transmission(transmission_id) -> bool:
	return str(transmission_id or "").startswith(TRANSMISSION_PREFIX)
