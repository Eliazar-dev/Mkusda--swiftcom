import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

from workflow import timing

NBO = ZoneInfo("Africa/Nairobi")


class TimingTests(unittest.TestCase):
    def due(self, h, m, hours):
        start = datetime(2026, 12, 1, h, m, tzinfo=NBO)
        return timing.add_active_hours(start, hours).astimezone(NBO)

    def test_daytime_has_no_pause(self):
        self.assertEqual(self.due(9, 0, 7).hour, 16)

    def test_pauses_overnight(self):
        d = self.due(21, 0, 5)  # 1h before 22:00, then 4h after 06:00
        self.assertEqual((d.day, d.hour), (2, 10))

    def test_starting_in_quiet_hours_waits_for_morning(self):
        d = self.due(23, 30, 3)
        self.assertEqual((d.day, d.hour), (2, 9))

    def test_urgent_halves_time(self):
        self.assertEqual(timing.effective_hours(6, date(2026, 12, 3), date(2026, 12, 2)), 3)
        self.assertEqual(timing.effective_hours(6, date(2026, 12, 20), date(2026, 12, 2)), 6)

    def test_next_month(self):
        self.assertTrue(timing.is_next_month(date(2027, 1, 9), date(2026, 12, 20)))
        self.assertFalse(timing.is_next_month(date(2026, 12, 28), date(2026, 12, 20)))


if __name__ == "__main__":
    unittest.main()
