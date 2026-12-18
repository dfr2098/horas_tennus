"""Pruebas del cálculo de jornada sin base de datos: python -m unittest tests.test_workday"""
from datetime import date, datetime, timedelta
import unittest
from zoneinfo import ZoneInfo

from app.workday import H, classify, day_type, night_seconds, spans_of, week_limits, week_start

MX = ZoneInfo("America/Mexico_City")
BASE = {"extra_daily": 4, "extra_days": 4, "triple_weekly": 4, "daily_total": 12,
        "daily": {"diurna": 8, "nocturna": 7, "mixta": 7.5}, "mixed_night": 3.5}
POLICIES = [(date(2026, 5, 1), date(2027, 1, 1), {**BASE, "weekly": 48, "extra_weekly": 9}, "p2026"),
            (date(2027, 1, 1), date(2028, 1, 1), {**BASE, "weekly": 46, "extra_weekly": 9}, "p2027"),
            (date(2028, 1, 1), None, {**BASE, "weekly": 44, "extra_weekly": 10}, "p2028")]
DAY = date(2026, 12, 9)


def at(day, hour, minute=0):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=MX)


def prior(**values):
    base = dict(ordinary=0, doble=0, triple=0, day_ordinary=0, day_worked=0, day_doble=0, doble_dates=set())
    return {**base, **{k: v * H if isinstance(v, (int, float)) else v for k, v in values.items()}}


def run(hours, night=0, day=DAY, before=None, emergency=False):
    return classify(int(hours * H), int(night * H), day, before or prior(), week_limits(POLICIES, day), emergency)


def hours(result):
    return {k: v / H for k, v in result.items() if k != "day_type" and v}


class NightTests(unittest.TestCase):
    def test_overnight_shift_is_nocturnal(self):
        spans = [(at(DAY, 22), at(DAY + timedelta(days=1), 6))]
        night = night_seconds(spans, MX)
        self.assertEqual(night, 8 * H)
        self.assertEqual(day_type(night), "nocturna")

    def test_evening_shift_is_mixed(self):
        night = night_seconds([(at(DAY, 15), at(DAY, 23))], MX)
        self.assertEqual(night, 3 * H)
        self.assertEqual(day_type(night), "mixta")

    def test_early_morning_counts_as_night(self):
        self.assertEqual(night_seconds([(at(DAY, 4), at(DAY, 12))], MX), 2 * H)
        self.assertEqual(day_type(0), "diurna")

    def test_three_and_a_half_hours_is_the_threshold(self):
        self.assertEqual(day_type(3.5 * H), "nocturna")
        self.assertEqual(day_type(3.5 * H - 1), "mixta")

    def test_breaks_are_excluded(self):
        events = [{"kind": "shift.started", "occurred_at": at(DAY, 22)},
                  {"kind": "break.started", "occurred_at": at(DAY + timedelta(days=1), 1)},
                  {"kind": "break.ended", "occurred_at": at(DAY + timedelta(days=1), 1, 30)}]
        work, pauses = spans_of(events, at(DAY + timedelta(days=1), 6))
        self.assertEqual(sum((b - a).total_seconds() for a, b in work), 7.5 * H)
        self.assertEqual(pauses, [(at(DAY + timedelta(days=1), 1), at(DAY + timedelta(days=1), 1, 30))])
        self.assertEqual(night_seconds(work, MX), 7.5 * H)


class LimitTests(unittest.TestCase):
    def test_week_starts_monday(self):
        self.assertEqual(week_start(date(2026, 12, 13)), date(2026, 12, 7))

    def test_transition_week_is_prorated(self):
        limits = week_limits(POLICIES, date(2026, 12, 31))
        self.assertAlmostEqual(limits["weekly"] / H, (4 * 48 + 3 * 46) / 7)
        self.assertEqual(limits["extra_weekly"], 9 * H)
        self.assertEqual(limits["policy_id"], "p2026")

    def test_2027_limit(self):
        self.assertEqual(week_limits(POLICIES, date(2027, 6, 2))["weekly"], 46 * H)

    def test_no_policy_before_reform(self):
        with self.assertRaises(Exception):
            week_limits(POLICIES, date(2026, 3, 4))


class OvertimeTests(unittest.TestCase):
    def test_ordinary_day(self):
        self.assertEqual(hours(run(8)), {"ordinary": 8})

    def test_daytime_overtime_is_double(self):
        self.assertEqual(hours(run(9)), {"ordinary": 8, "doble": 1})

    def test_nocturnal_daily_maximum_is_seven(self):
        result = run(8, night=8)
        self.assertEqual(result["day_type"], "nocturna")
        self.assertEqual(hours(result), {"ordinary": 7, "doble": 1})

    def test_mixed_daily_maximum_is_seven_and_a_half(self):
        result = run(8, night=3)
        self.assertEqual(result["day_type"], "mixta")
        self.assertEqual(hours(result), {"ordinary": 7.5, "doble": 0.5})

    def test_weekly_ordinary_limit(self):
        self.assertEqual(hours(run(8, before=prior(ordinary=44))), {"ordinary": 4, "doble": 4})

    def test_second_shift_same_day(self):
        before = prior(ordinary=8, day_ordinary=8, day_worked=8)
        self.assertEqual(hours(run(3, before=before)), {"doble": 3})

    def test_double_limited_to_four_hours_a_day(self):
        self.assertEqual(hours(run(12)), {"ordinary": 8, "doble": 4})

    def test_more_than_twelve_hours_is_excess(self):
        self.assertEqual(hours(run(13)), {"ordinary": 8, "doble": 4, "exceso": 1})

    def test_weekly_double_cap_then_triple(self):
        before = prior(ordinary=16, doble=8, doble_dates={DAY - timedelta(1), DAY - timedelta(2)})
        self.assertEqual(hours(run(10, before=before)), {"ordinary": 8, "doble": 1, "triple": 1})

    def test_doubles_on_at_most_four_days(self):
        dates = {DAY - timedelta(days=i) for i in range(1, 3)} | {DAY + timedelta(days=i) for i in range(1, 3)}
        before = prior(ordinary=32, doble=4, doble_dates=dates)
        self.assertEqual(hours(run(9, before=before)), {"ordinary": 8, "triple": 1})

    def test_same_day_keeps_its_double_slot(self):
        dates = {DAY} | {DAY - timedelta(days=i) for i in range(1, 4)}
        before = prior(ordinary=40, doble=5, day_ordinary=8, day_worked=10, day_doble=2, doble_dates=dates)
        self.assertEqual(hours(run(2, before=before)), {"doble": 2})

    def test_triple_cap_then_excess(self):
        before = prior(ordinary=40, doble=9, triple=4, doble_dates={DAY - timedelta(1)})
        self.assertEqual(hours(run(10, before=before)), {"ordinary": 8, "exceso": 2})

    def test_emergency_is_not_overtime(self):
        self.assertEqual(hours(run(11, emergency=True)), {"ordinary": 8, "emergencia": 3})

    def test_transition_week_ordinary(self):
        day = date(2027, 1, 1)
        before = prior(ordinary=40, day_ordinary=0)
        result = run(8, day=day, before=before)
        self.assertAlmostEqual(result["ordinary"] / H, (4 * 48 + 3 * 46) / 7 - 40, places=3)


if __name__ == "__main__":
    unittest.main()
