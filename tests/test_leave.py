"""Vacaciones y días de descanso obligatorio sin base de datos: python -m unittest tests.test_leave"""
from datetime import date, timedelta
import unittest

from app.leave import add_months, count_workdays, entitlement, legal_holidays, longest_run, periods


class EntitlementTests(unittest.TestCase):
    def test_article_76_table(self):
        expected = {1: 12, 2: 14, 3: 16, 4: 18, 5: 20, 6: 22, 10: 22, 11: 24, 15: 24, 16: 26, 20: 26, 21: 28,
                    25: 28, 26: 30, 31: 32}
        for year, days in expected.items():
            self.assertEqual(entitlement(year), days, year)

    def test_periods_are_earned_on_each_anniversary(self):
        hired = date(2020, 3, 1)
        self.assertEqual(periods(hired, date(2021, 2, 28), 0), [])
        rows = periods(hired, date(2026, 12, 17), 0)
        self.assertEqual([r["days"] for r in rows], [12, 14, 16, 18, 20, 22])
        self.assertEqual(rows[0]["earned"], date(2021, 3, 1))
        self.assertEqual(rows[0]["deadline"], date(2021, 9, 1))

    def test_used_days_consume_the_oldest_period_first(self):
        rows = periods(date(2023, 1, 10), date(2026, 1, 10), 20)
        self.assertEqual([(r["used"], r["remaining"]) for r in rows], [(12, 0), (8, 6), (0, 16)])

    def test_leap_day_hire_and_month_ends(self):
        self.assertEqual(periods(date(2024, 2, 29), date(2025, 3, 1), 0)[0]["earned"], date(2025, 2, 28))
        self.assertEqual(add_months(date(2026, 8, 31), 6), date(2027, 2, 28))
        self.assertEqual(add_months(date(2027, 8, 31), 6), date(2028, 2, 29))
        self.assertEqual(add_months(date(2026, 7, 15), 6), date(2027, 1, 15))


class HolidayTests(unittest.TestCase):
    def test_article_74_dates(self):
        self.assertEqual(sorted(legal_holidays(2026)), [date(2026, 1, 1), date(2026, 2, 2), date(2026, 3, 16),
                                                        date(2026, 5, 1), date(2026, 9, 16), date(2026, 11, 16),
                                                        date(2026, 12, 25)])
        self.assertEqual(sorted(legal_holidays(2027))[1:3], [date(2027, 2, 1), date(2027, 3, 15)])
        self.assertIn(date(2027, 11, 15), legal_holidays(2027))

    def test_executive_transition_every_six_years(self):
        self.assertIn(date(2030, 10, 1), legal_holidays(2030))
        self.assertIn(date(2024, 10, 1), legal_holidays(2024))
        self.assertNotIn(date(2027, 10, 1), legal_holidays(2027))
        self.assertIn(date(2018, 12, 1), legal_holidays(2018))


class WorkdayTests(unittest.TestCase):
    def test_holidays_and_rest_days_are_not_counted(self):
        holidays = legal_holidays(2026) | legal_holidays(2027)
        monday_to_saturday = lambda d: d.isoweekday() != 7
        self.assertEqual(count_workdays(date(2026, 12, 21), date(2027, 1, 2), holidays, monday_to_saturday), 10)
        monday_to_friday = lambda d: d.isoweekday() <= 5
        self.assertEqual(count_workdays(date(2026, 12, 21), date(2027, 1, 2), holidays, monday_to_friday), 8)
        self.assertEqual(count_workdays(date(2026, 12, 25), date(2026, 12, 25), holidays, monday_to_saturday), 0)

    def test_longest_run(self):
        start = date(2026, 12, 1)
        days = [start + timedelta(days=i) for i in (0, 1, 2, 4, 5, 6, 7, 8, 9, 10)]
        self.assertEqual(longest_run(days), (date(2026, 12, 5), date(2026, 12, 11), 7))
        self.assertIsNone(longest_run([]))


if __name__ == "__main__":
    unittest.main()
