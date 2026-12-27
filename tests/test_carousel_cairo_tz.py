"""توقيت القاهرة: لو tzdata مش موجودة، القرار مايتقلبش على ساعة الـUTC."""
import unittest
from datetime import datetime, timedelta
from unittest import mock

from autovideo.carousel import auto, cairo, publish, publish_dupe


class CairoTzTests(unittest.TestCase):
    def test_winter_offset_is_two_hours(self):
        dt = datetime(2026, 12, 28, 5, 30, tzinfo=cairo.cairo_tz())
        self.assertEqual(dt.utcoffset(), timedelta(hours=2))

    def test_summer_offset_comes_from_tzdata(self):
        # مصر بترجع التوقيت الصيفي (+3) من آخر جمعة أبريل لآخر خميس أكتوبر.
        dt = datetime(2026, 7, 1, 5, 30, tzinfo=cairo.cairo_tz())
        self.assertEqual(dt.utcoffset(), timedelta(hours=3))

    def test_without_tzdata_it_falls_back_to_plus_two_not_utc(self):
        with mock.patch("zoneinfo.ZoneInfo", side_effect=Exception("no tzdata")):
            tz = cairo.cairo_tz()
        self.assertEqual(tz.utcoffset(None), timedelta(hours=2))


class ConsumersUseCairoTests(unittest.TestCase):
    """اللي بيستهلك التوقيت بياخد القاهرة، مش ساعة الـrunner."""

    def test_slot_hour_of_a_graph_timestamp_is_cairo(self):
        # 03:30 UTC = 05:30 القاهرة - سلوت أذكار الصباح، مش سلوت آية.
        self.assertEqual(publish_dupe._cairo_hour("2026-12-28T03:30:00+0000"), 5)

    def test_post_day_of_a_graph_timestamp_is_cairo(self):
        # 22:30 UTC يوم 27 = 00:30 القاهرة يوم 28.
        self.assertEqual(publish._cairo_day("2026-12-27T22:30:00+0000"),
                         "2026-12-28")

    def test_slot_mode_reads_the_hour_it_is_given(self):
        self.assertEqual(auto.slot_mode(datetime(2026, 12, 28, 5, 30)),
                         ("adhkar", 0))
