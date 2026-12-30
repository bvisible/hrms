# //// Neoffice — added file (no upstream equivalent): the hours of whoever works a schedule, its leeway and the
# //// hours over beyond it (asked on 30.12.2026).
"""The hours of a day set by a work schedule: 8 to 12 and 13 to 17, with an hour of leeway after it.

The week of the drawing: Monday as planned, Tuesday until 18:00 (an hour of leeway), Wednesday until 19:30 (an hour of leeway and one
and a half over), Thursday from 9 to 18 (nothing moves), Friday until 16:30 (half an hour short). And the rates: 25 % for an hour over,
50 % on a Sunday, 25 % at night, the highest only unless the company adds them up.
"""

import datetime

from frappe.tests.utils import FrappeTestCase

from hrms.hr.working_time import balance, payable, rules, schedule
from hrms.hr.working_time.supplements import supplement_lines
from hrms.hr.working_time.week import Facts, compute_week

MONDAY = datetime.date(2027, 1, 11)
SUNDAY_FROM_THE_EVE = {"label": "Sunday", "weekdays": [6], "from": "23:00", "to": "23:00", "percent": 50}
NIGHT = {"label": "Night", "from": "23:00", "to": "06:00", "percent": 25}
HOLIDAY = {
	"label": "Public holiday",
	"day_type": "public_holiday",
	"from": "23:00",
	"to": "23:00",
	"percent": 50,
}


class Rules(dict):
	def get(self, key, default=None):
		rules.rule(key)
		return super().get(key, default)


COMPANY = Rules(
	target=rules.WORK_SCHEDULE,
	pro_rata=True,
	tolerance_fate=rules.COMPENSATED,
	overtime_fate=rules.COMPENSATED,
	overtime_supplement_percent=25,
	overtime_from_minutes=10,
	employer_order_required=True,
	time_range_supplements=[SUNDAY_FROM_THE_EVE, NIGHT, HOLIDAY],
	supplements_cumulate=False,
	legal_weekly_maximum=50,
)
PLAN = schedule.Plan(periods=((8.0, 12.0), (13.0, 17.0)), early=0, late=60)


def day(offset):
	return MONDAY + datetime.timedelta(days=offset)


def at(offset, text):
	hours, minutes = map(int, text.split(":"))
	return datetime.datetime.combine(day(offset), datetime.time()) + datetime.timedelta(
		hours=hours, minutes=minutes
	)


def worked(offset, *periods):
	return [(at(offset, start), at(offset, end)) for start, end in periods]


def facts(clock, **more):
	given = {
		"plans": {day(n): PLAN for n in range(5)},
		"intervals": {day(n): worked(n, *periods) for n, periods in clock.items()},
		"counted": (day(0), day(6)),
	}
	return Facts(**{**given, **more})


FULL = (("08:00", "12:00"), ("13:00", "17:00"))
WEEK = {
	0: FULL,
	1: (("08:00", "12:00"), ("13:00", "18:00")),
	2: (("08:00", "12:00"), ("13:00", "19:30")),
	3: (("09:00", "12:00"), ("13:00", "18:00")),
	4: (("08:00", "12:00"), ("13:00", "16:30")),
}


class TestTheDaysOfASchedule(FrappeTestCase):
	def test_the_week_of_the_drawing(self):
		week = compute_week(COMPANY, facts(WEEK), MONDAY)
		self.assertEqual((week.due, week.done), (40, 43))
		self.assertEqual([d["flex"] for d in week.days], [0, 1, 1, 0, -0.5, 0, 0])
		self.assertEqual([d["over"] for d in week.days], [0, 0, 1.5, 0, 0, 0, 0])
		self.assertEqual((week.flex, week.over), (1.5, 1.5))
		self.assertTrue(week.needs_approval)

	def test_the_leeway_may_count_for_nothing(self):
		week = compute_week(Rules(COMPANY, tolerance_fate=rules.LOST), facts(WEEK), MONDAY)
		self.assertEqual((week.flex, week.tolerance, week.over), (-0.5, 2, 1.5))

	def test_a_few_minutes_are_no_hour_over(self):
		week = compute_week(COMPANY, facts({**WEEK, 0: (("07:52", "12:00"), ("13:00", "17:00"))}), MONDAY)
		self.assertEqual(week.days[0]["over"], 0)
		self.assertAlmostEqual(week.days[0]["flex"], 8 / 60, places=3)

	def test_part_time_follows_the_rate_unless_the_schedule_is_the_persons(self):
		half = compute_week(COMPANY, facts({}, activity_rate=50), MONDAY)
		self.assertEqual(half.due, 20)
		own = schedule.Plan(periods=((8.0, 12.0),), late=60, own=True)
		theirs = compute_week(
			COMPANY, facts({}, activity_rate=50, plans={day(n): own for n in range(5)}), MONDAY
		)
		self.assertEqual(theirs.due, 20)

	def test_a_closing_day_and_a_leave_owe_nothing(self):
		week = compute_week(
			COMPANY,
			facts(
				{n: FULL for n in (2, 3)},
				closed={day(0)},
				attendance={
					day(1): {"status": "On Leave", "paid_leave": True, "leave": "paid", "working_hours": 0},
					day(4): {
						"status": "On Leave",
						"paid_leave": False,
						"leave": "unpaid",
						"working_hours": 0,
					},
				},
			),
			MONDAY,
		)
		self.assertEqual((week.flex, week.over), (0, 0))
		self.assertEqual(week.days[0]["kind"], "closed")

	def test_a_day_given_back_is_taken_from_the_hours(self):
		week = compute_week(
			COMPANY,
			facts(
				{n: FULL for n in (0, 1, 2, 3)},
				attendance={
					day(4): {
						"status": "On Leave",
						"paid_leave": True,
						"leave": "compensatory",
						"working_hours": 0,
					}
				},
			),
			MONDAY,
		)
		self.assertEqual(week.flex, -8)

	def test_a_day_that_has_not_come_owes_nothing_yet(self):
		week = compute_week(COMPANY, facts({0: FULL}, counted=(day(0), day(0))), MONDAY)
		self.assertEqual((week.due, week.flex), (40, 0))

	def test_a_pause_of_the_company_owes_and_brings_nothing(self):
		week = compute_week(COMPANY, facts(WEEK, pauses=((day(2), day(3)),)), MONDAY)
		self.assertEqual([d["out"] for d in week.days], [False, False, True, True, False, False, False])
		self.assertEqual((week.due, week.flex, week.over), (24, 0.5, 0))
		stopped = compute_week(COMPANY, facts(WEEK, pauses=((day(1), None),)), MONDAY)
		self.assertEqual((stopped.due, stopped.flex, stopped.over), (8, 0, 0))

	def test_a_day_is_kept_with_its_plan_and_its_rate(self):
		week = compute_week(COMPANY, facts({}, activity_rate=80), MONDAY)
		self.assertEqual(
			week.days[0]["plan"],
			{"periods": [[8.0, 12.0], [13.0, 17.0]], "early": 0, "late": 60, "own": False, "rate": 80},
		)
		self.assertIsNone(week.days[5]["plan"])
		again = {day(n): schedule._plan(week.days[n]["plan"]) for n in range(5)}
		later = compute_week(COMPANY, facts({}, activity_rate=50, plans=again), MONDAY)
		self.assertEqual(later.due, 32, "the rate of today does not touch a day that is over")

	def test_a_lunch_nobody_clocked_is_taken_out(self):
		day_in_one = compute_week(
			COMPANY, facts({0: (("08:00", "17:00"),)}, counted=(day(0), day(0))), MONDAY
		)
		self.assertEqual((day_in_one.done, day_in_one.flex), (8, 0))
		corrected = compute_week(
			COMPANY,
			facts(
				{0: (("08:00", "17:00"),)},
				counted=(day(0), day(0)),
				attendance={day(0): {"status": "Present", "working_hours": 9, "corrected": "Worked through"}},
			),
			MONDAY,
		)
		self.assertEqual((corrected.done, corrected.flex), (9, 1), "the hours HR wrote are taken as they are")

	def test_a_departure_nobody_clocked_takes_no_hours_away_and_is_shown(self):
		week = compute_week(
			COMPANY, facts({0: (("08:00", "12:00"),)}, unfinished={day(0)}, counted=(day(0), day(0))), MONDAY
		)
		self.assertEqual((week.flex, week.over, week.days[0]["to_check"]), (0, 0, "unfinished"))

	def test_a_working_day_without_a_clock_is_shown_to_check(self):
		week = compute_week(COMPANY, facts({}, counted=(day(0), day(0))), MONDAY)
		self.assertEqual(
			(week.flex, week.days[0]["to_check"], week.days[1]["to_check"]), (-8, "nothing", None)
		)

	def test_a_person_present_without_a_clock_did_their_day(self):
		week = compute_week(
			COMPANY,
			facts(
				{n: FULL for n in range(4)}, attendance={day(4): {"status": "Present", "working_hours": 0}}
			),
			MONDAY,
		)
		self.assertEqual((week.done, week.flex), (40, 0))


class TestTheRates(FrappeTestCase):
	"""LTr 17b, 18, 19, 20a; OLT 1 art. 33 al. 4: of two supplements for the same time, the most favourable."""

	def lines(self, clock, **more):
		given = dict(COMPANY, **more.pop("rules", {}))
		week = compute_week(Rules(given), facts(clock, **more), MONDAY)
		return week.days

	def test_a_sunday_runs_from_saturday_23_to_sunday_23(self):
		found = supplement_lines(COMPANY, worked(5, ("22:00", "24:00")) + worked(6, ("22:00", "24:00")))
		self.assertEqual(
			[(line["date"], line["label"], line["hours"], line["percent"]) for line in found],
			[(day(5), "Sunday", 1, 50), (day(6), "Sunday", 1, 50), (day(6), "Night", 1, 25)],
		)

	def test_a_public_holiday_begins_on_its_eve(self):
		found = supplement_lines(COMPANY, worked(1, ("22:30", "23:30")), {day(2): "holiday"})
		self.assertEqual([(line["label"], line["hours"]) for line in found], [("Public holiday", 0.5)])

	def test_an_hour_over_at_night_earns_the_highest_rate_only(self):
		night = self.lines({0: (("08:00", "12:00"), ("13:00", "17:00"), ("21:00", "24:00"))})[0]
		self.assertEqual(night["over_lines"], [{"hours": 2, "percent": 25}, {"hours": 1, "percent": 0}])
		added = self.lines(
			{0: (("08:00", "12:00"), ("13:00", "17:00"), ("21:00", "24:00"))},
			rules={"supplements_cumulate": True},
		)[0]
		self.assertEqual(added["over_lines"], [{"hours": 3, "percent": 25}])

	def test_a_sunday_worked_is_over_and_its_50_percent_covers_the_25(self):
		sunday = self.lines({6: (("08:00", "12:00"),)})[6]
		self.assertEqual((sunday["over"], sunday["over_lines"]), (4, [{"hours": 4, "percent": 0}]))

	def test_a_company_that_pays_more_for_an_hour_over_than_for_a_sunday_pays_the_difference(self):
		sunday = self.lines({6: (("08:00", "12:00"),)}, rules={"overtime_supplement_percent": 75})[6]
		self.assertEqual(sunday["over_lines"], [{"hours": 4, "percent": 25}])


class TestTheTwoAccounts(FrappeTestCase):
	def line(self, number, flex=0.0, over=0.0, percent=25):
		return balance.WeekLine(
			monday=MONDAY + datetime.timedelta(weeks=number),
			over=over,
			flex=flex,
			over_lines=[{"hours": over, "percent": percent}] if over else [],
		)

	def counted(self, given, weeks, on=datetime.date(2027, 2, 28)):
		return balance.compute_balance(given, weeks, on)

	def test_given_back_the_hours_stay_until_they_are_taken(self):
		found = self.counted(COMPANY, [self.line(0, 1.5, 1.5), self.line(1, -2.5)])
		self.assertEqual((found.flex, found.over_left, found.total), (0, 0.5, 0.5))
		self.assertEqual(found.payable, [])

	def test_paid_they_leave_at_the_end_of_the_month_with_their_supplement(self):
		found = self.counted(
			Rules(COMPANY, overtime_fate=rules.PAID), [self.line(0, 1.5, 3), self.line(1, 0, 2, 0)]
		)
		self.assertEqual(
			[(str(item["on"]), item["hours"], item["supplement_percent"]) for item in found.payable],
			[("2027-01-31", 2, 0), ("2027-01-31", 3, 25)],
		)
		self.assertEqual((found.flex, found.over_left), (1.5, 0))

	def test_the_last_day_of_the_month_pays_its_own_month(self):
		found = self.counted(
			Rules(COMPANY, overtime_fate=rules.PAID), [self.line(0, 0, 3)], on=datetime.date(2027, 1, 31)
		)
		self.assertEqual([item["hours"] for item in found.payable], [3])

	def test_part_of_the_hours_over_accepted_the_best_paid_first(self):
		lines = [{"hours": 2, "percent": 25}, {"hours": 1, "percent": 0}]
		self.assertEqual(
			schedule.accepted(lines, 2.5), [{"hours": 2, "percent": 25}, {"hours": 0.5, "percent": 0}]
		)
		self.assertEqual(schedule.accepted(lines, 0), [])

	def test_the_leeway_paid_is_paid_without_supplement_and_hours_short_wait(self):
		given = Rules(COMPANY, tolerance_fate=rules.PAID)
		self.assertEqual(
			[
				(item["hours"], item["supplement_percent"])
				for item in self.counted(given, [self.line(0, 2)]).payable
			],
			[(2, 0)],
		)
		self.assertEqual(self.counted(given, [self.line(0, -2)]).flex, -2)

	def test_whoever_leaves_is_paid_both_accounts(self):
		last = datetime.date(2027, 1, 31)
		found = payable.collect(
			COMPANY,
			last.replace(day=1),
			last,
			balance=self.counted(COMPANY, [self.line(0, 1, 2)], last),
			relieving_date=last,
		)
		self.assertEqual(
			[(line["kind"], line["hours"], line["supplement_percent"]) for line in found["lines"]],
			[("balance_at_exit", 2, 25), ("balance_at_exit", 1, 0)],
		)


class TestTheBalanceOfToday(FrappeTestCase):
	def test_it_goes_as_far_as_the_days_that_are_over(self):
		weeks = [
			balance.WeekLine(monday=MONDAY, flex=1.0),
			balance.WeekLine(monday=day(7), flex=0.5, over_lines=[{"hours": 2, "percent": 25}]),
		]
		wednesday = day(9)
		self.assertEqual(balance.compute_balance(COMPANY, weeks, wednesday).flex, 1)
		today = balance.compute_balance(COMPANY, weeks, wednesday, running=True)
		self.assertEqual((today.flex, today.over_left, today.total), (1.5, 2, 3.5))

	def test_the_week_that_runs_is_not_paid_before_its_month(self):
		paid = Rules(COMPANY, overtime_fate=rules.PAID)
		weeks = [balance.WeekLine(monday=day(14), over_lines=[{"hours": 2, "percent": 25}])]
		# 25 to 31 January 2027, read on the Friday: nothing fell due yet
		today = balance.compute_balance(paid, weeks, day(18), running=True)
		self.assertEqual((today.payable, today.over_left), ([], 2))
