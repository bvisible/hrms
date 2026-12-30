//// Neoffice — added file (no upstream equivalent): what the hiring wizard asks, on a site with the Swiss payroll and
//// without it, and the account every hire ends with (30.12.2026).
// Run: node --test hrms/payroll/page/swiss_employee_wizard/swiss_employee_wizard.test.js

const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const SOURCE = fs.readFileSync(path.join(__dirname, "swiss_employee_wizard.js"), "utf8");

// The page's script in a desk made of stubs; the class is read from the script's own scope. `drawn` keeps what goes on
// the page, `clicks` what a button does.
function wizard({
	defaults = {},
	data = {},
	access = true,
	giver = { every: true },
	mode = null,
	wrong = [],
	answer = {},
} = {}) {
	const said = [];
	const asked = [];
	const refused = [];
	const opened = [];
	const went = [];
	const drawn = [];
	const clicks = {};
	const node = (name) => ({
		empty: () => node(name),
		append: (html) => (drawn.push(html), node(name)),
		html: (html) => (drawn.push(html), node(name)),
		find: (selector) => node(selector),
		on: (event, run) => ((clicks[name] = run), node(name)),
		addClass: () => node(name),
	});
	const sandbox = {
		__: (text, args) => String(text).replace(/\{(\d)\}/g, (all, n) => (args ? args[n] : all)),
		flt: (value) => Number(value) || 0,
		format_currency: (value, currency) => `${currency} ${value}`,
		frappe: {
			pages: { "swiss-employee-wizard": {} },
			utils: { escape_html: (text) => String(text) },
			datetime: { str_to_user: (date) => date },
			defaults: { get_user_default: () => "House" },
			msgprint: (text) => said.push(text),
			set_route: (...route) => went.push(route),
			xcall: async (method, args) => (asked.push({ method, args }), wrong),
			call: async (request) => (asked.push(request), { message: answer }),
			boot: {},
		},
		neoffice_theme: {
			employee_access: {
				summary: (given) => [`Account created: ${given.user}`],
				refusal: (refusal) => `Refused: ${refusal.error}`,
				say_refusal: (refusal) => refused.push(refusal.error),
				stops: (controller, again) => ((controller.again = again), controller.stopped),
				open_window: (doc, hooks) => opened.push({ doc, hooks }),
				not_theirs: () => "An administrator gives it",
			},
		},
	};
	vm.createContext(sandbox);
	vm.runInContext(SOURCE, sandbox);
	const one = Object.create(vm.runInContext("SwissEmployeeWizard", sandbox).prototype);
	Object.assign(one, {
		data,
		defaults,
		mode,
		genders: [],
		with_access: access,
		giver,
		with_badges: true,
		body: node("body"),
		page: { set_title: () => {} },
	});
	return { one, said, asked, refused, opened, went, drawn, clicks };
}
const PAYROLL = { payroll: true, structures: ["Monthly"] };
const NO_PAYROLL = { payroll: false, structures: [] };
const field = (one, step, name) => one.fields_for(step).find((f) => f.fieldname === name);
const RES = { employee: "HR-EMP-9", employee_name: "Marc Paysage" };

const steps = (options) =>
	Array.from(wizard({ defaults: PAYROLL, ...options }).one.steps(), (s) => s.key);

test("everything about the person first, then the access, last before the check", () => {
	assert.deepStrictEqual(steps(), ["person", "job", "tax", "badge", "access", "review"]);
});

test("no access step where none is given: whoever may not, no theme, a record to finish", () => {
	const without = ["person", "job", "tax", "badge", "review"];
	assert.deepStrictEqual(steps({ giver: { every: false } }), without);
	// The Construction module alone: a bookkeeper would get it too.
	assert.deepStrictEqual(steps({ giver: { every: false, field: true } }), without);
	assert.deepStrictEqual(steps({ access: false }), without);
	assert.deepStrictEqual(steps({ mode: "finish" }), without);
});

test("the e-mail is the login: asked wherever the account is made with the record", () => {
	const email = (options) =>
		field(wizard({ defaults: PAYROLL, ...options }).one, "person", "email");
	assert.strictEqual(email().reqd, 1);
	assert.match(email().description, /login to Neoffice/);
	assert.strictEqual(email({ giver: { every: false } }).reqd, 0);
	assert.strictEqual(email({ mode: "finish" }).reqd, 0);
});

test("the salary is asked where a salary structure keeps it, and nowhere else", () => {
	assert.strictEqual(field(wizard({ defaults: PAYROLL }).one, "job", "base").hidden, 0);
	assert.strictEqual(field(wizard({ defaults: NO_PAYROLL }).one, "job", "base").hidden, 1);
});

test("with several salary structures, a salary without one is not let through", () => {
	const defaults = { payroll: true, structures: ["Monthly", "Hourly"] };
	assert.strictEqual(
		wizard({ defaults, data: { base: 5200 } }).one.salary_without_structure(),
		true,
	);
	assert.strictEqual(
		wizard({
			defaults,
			data: { base: 5200, salary_structure: "Hourly" },
		}).one.salary_without_structure(),
		false,
	);
	assert.strictEqual(wizard({ defaults, data: {} }).one.salary_without_structure(), false);
	// The company's only one is taken by the server.
	assert.strictEqual(
		wizard({ defaults: PAYROLL, data: { base: 5200 } }).one.salary_without_structure(),
		false,
	);
});

const CHOICE = {
	value: () => ({ kind: "office", template: "Reception" }),
	raw: () => ({ kind: "office" }),
};

test("the check says whether the invitation leaves at once", () => {
	const said = (raw) => {
		const { one } = wizard({ defaults: NO_PAYROLL });
		one.keep_access({ ...CHOICE, raw: () => raw, trades_said: () => "Role: Reception" });
		return one.access_said();
	};
	assert.strictEqual(
		said({ kind: "office", invite: 1 }),
		"Tailored access to Neoffice · Role: Reception · the invitation leaves at once",
	);
	assert.match(
		said({ kind: "field", invite: 0 }),
		/^Construction module .*the invitation is sent later$/,
	);
});

test("the last button makes the record and the account in one request, and the last page asks nothing", async () => {
	const answer = { ...RES, access: { ok: true, user: "essais+marc@neoemail.ch" } };
	const { one, asked, drawn } = wizard({
		defaults: NO_PAYROLL,
		data: { first_name: "Marc" },
		answer,
	});
	one.keep_access(CHOICE);
	await one.create();
	assert.strictEqual(asked.length, 1, "one request: nobody is left between the two");
	assert.match(asked[0].method, /create_employee$/);
	assert.deepStrictEqual(JSON.parse(asked[0].args.access), {
		kind: "office",
		template: "Reception",
	});
	assert.match(drawn.at(-1), /Account created: essais\+marc@neoemail\.ch/);
	assert.doesNotMatch(drawn.join(""), /work in Neoffice\?|the record is enough/);
});

test("an account refused makes nothing: the page stays, with the answers", async () => {
	const data = { first_name: "Marc" };
	const { one, refused, drawn } = wizard({
		data,
		answer: { refused: { ok: false, error: "licence_full" } },
	});
	one.keep_access(CHOICE);
	await one.create();
	assert.deepStrictEqual(refused, ["licence_full"]);
	assert.deepStrictEqual(drawn, []);
	assert.ok(!one.hired);
	assert.strictEqual(one.data.first_name, "Marc");
});

test("without the theme's window the page says it and asks nothing", () => {
	const { one, drawn } = wizard({
		defaults: PAYROLL,
		data: { first_name: "Marc" },
		access: false,
	});
	one.render_done(RES, "");
	assert.match(drawn.at(-1), /No account/);
});

test("the payslips and the payroll are spoken of only where the payroll runs", () => {
	const page = (defaults) => {
		const { one, drawn } = wizard({ defaults, data: { first_name: "Marc" } });
		one.render_done(RES, "");
		return drawn.join("");
	};
	assert.match(page(PAYROLL), /Payslips printed[\s\S]*Monthly Payroll/);
	assert.doesNotMatch(page(NO_PAYROLL), /Payslips|Monthly Payroll/);
});

test("a page opens at its top, whatever the page before was scrolled to", () => {
	const { one } = wizard({ defaults: NO_PAYROLL, data: { first_name: "Marc" } });
	const screen = { scrollTop: 640, parentElement: null };
	const stage = { scrollTop: 0, parentElement: screen };
	one.body[0] = { scrollTop: 0, parentElement: stage };
	one.render_done(RES, "");
	assert.strictEqual(screen.scrollTop, 0);
});

test("the salary recorded is said by its amount, not by the number of its document", () => {
	const { one, drawn } = wizard({ defaults: PAYROLL, data: { first_name: "Marc", base: 5200 } });
	one.render_done({ ...RES, structure_assignment: "HR-SSA-26-12-00001" }, "");
	assert.match(drawn.join(""), /Salary recorded \(CHF 5200\)/);
	assert.doesNotMatch(drawn.join(""), /HR-SSA/);
});

test("whoever gives no access makes the record, and is told who gives it", async () => {
	const { one, asked, drawn } = wizard({
		defaults: NO_PAYROLL,
		data: { first_name: "Marc" },
		giver: { every: false },
		answer: RES,
	});
	await one.create();
	assert.strictEqual(asked[0].args.access, null);
	assert.match(drawn.at(-1), /An administrator gives it/);
	assert.doesNotMatch(drawn.at(-1), /Construction module/);
});

test("whoever gives the Construction module alone may give it, and is not made to", async () => {
	const { one, drawn, clicks, opened } = wizard({
		defaults: NO_PAYROLL,
		data: { first_name: "Marc", email: "essais+marc@neoemail.ch" },
		giver: { every: false, field: true },
		answer: RES,
	});
	await one.create();
	assert.match(drawn.at(-1), /An administrator gives it[\s\S]*Construction module yourself/);
	assert.strictEqual(opened.length, 0);
	clicks[".sew-give"]();
	assert.strictEqual(opened[0].doc.name, "HR-EMP-9");
	opened[0].hooks.after_give({ user: "essais+marc@neoemail.ch" });
	assert.match(drawn.at(-1), /Account created: essais\+marc@neoemail\.ch/);
});

test("the access step is not left while something stops the choice", async () => {
	const { one } = wizard({ defaults: NO_PAYROLL, data: { first_name: "Marc" } });
	Object.assign(one, { render_step: () => {}, unmark_missing: () => {}, step: 4 });
	one.access = { stopped: true };
	await one.next();
	assert.strictEqual(one.step, 4);
	one.access = { stopped: false };
	await one.next();
	assert.strictEqual(one.step, 5);
});

test("a seat freed since the access step was drawn: the hire goes on, and only from that step", async () => {
	const { one } = wizard({ defaults: NO_PAYROLL, data: { first_name: "Marc" } });
	Object.assign(one, { render_step: () => {}, unmark_missing: () => {}, step: 4 });
	one.access = { stopped: true };
	await one.next();
	one.access.stopped = false;
	await one.access.again();
	assert.strictEqual(one.step, 5);
	one.step = 3;
	await one.access.again();
	assert.strictEqual(one.step, 3);
});

// A page of the wizard with its fields, and what « Continue » does on it.
function on_a_page(names, wrong) {
	const all = wizard({ defaults: NO_PAYROLL, data: { first_name: "Marc" }, wrong });
	const marked = [];
	Object.assign(all.one, {
		step: 0,
		form: { get_field: (name) => names.includes(name) || undefined },
		collect: () => true,
		unmark_missing: () => {},
		mark_missing: (list) => marked.push(...list),
		render_step: () => {},
	});
	return { ...all, marked };
}

test("a wrong answer is said on the page where it was typed, and the next page does not open", async () => {
	const wrong = [{ field: "date_of_birth", message: "Born tomorrow" }];
	const { one, said, marked } = on_a_page(["first_name", "date_of_birth"], wrong);
	await one.next();
	assert.strictEqual(one.step, 0);
	assert.deepStrictEqual(marked, ["date_of_birth"]);
	assert.match(said[0], /Born tomorrow/);
});

test("an address that cannot be the login is said on the page where it was typed", async () => {
	const wrong = [{ field: "email", refusal: { error: "email_taken" } }];
	const { one, said, marked, asked } = on_a_page(["first_name", "email"], wrong);
	await one.next();
	assert.strictEqual(asked[0].args.with_account, 1);
	assert.strictEqual(one.step, 0);
	assert.deepStrictEqual(marked, ["email"]);
	assert.match(said[0], /Refused: email_taken/);
});

test("what is wrong on another page does not hold this one, and two clicks move by one page", async () => {
	const { one, said } = on_a_page(["first_name"], [{ field: "iban", message: "Wrong IBAN" }]);
	await Promise.all([one.next(), one.next()]);
	assert.strictEqual(one.step, 1);
	assert.deepStrictEqual(said, []);
});

test("back on the page after somebody was hired, the next hire starts; one left half way is still there", () => {
	const { one } = wizard({ defaults: NO_PAYROLL, data: { first_name: "Marc" } });
	const began = [];
	one.start = () => began.push(one.data);
	one.after_a_hire();
	assert.deepStrictEqual(began, []);
	one.render_done(RES, "");
	one.after_a_hire();
	assert.strictEqual(began.length, 1);
	assert.strictEqual(began[0].first_name, undefined);
});

test("what is erased on the way back leaves the answers", () => {
	const data = { first_name: "Marc", email: "essais+marc@neoemail.ch", base: 5200 };
	const { one } = wizard({ defaults: NO_PAYROLL, data });
	one.form = {
		fields: [{ fieldname: "first_name" }, { fieldname: "email" }],
		get_values: () => ({ first_name: "Marc" }),
	};
	// Still being filled: an empty field was erased by nobody.
	one.collect();
	assert.strictEqual(one.data.email, "essais+marc@neoemail.ch");
	one.form.filled = true;
	one.collect();
	// What another page holds stays.
	assert.deepStrictEqual({ ...one.data }, { first_name: "Marc", email: null, base: 5200 });
});
