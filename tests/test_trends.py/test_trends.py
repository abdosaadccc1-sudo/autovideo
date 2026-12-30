#!/usr/bin/env python3
"""Google Trends: قراءة الـRSS، وتطبيع، ومقارنة بالمواضيع بتاعتنا.

القواعد: عنصر بلا عنوان بيتشال، XML غلط = []، ورد مش 200 = []. المقارنة
استشارية بس — بترجّع المطابقات ومبتقررش حاجة.
"""
import unittest

import helpers  # noqa: F401

from autovideo.script import trends

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0">
  <channel>
    <title>Daily Search Trends</title>
    <item>
      <title>صبر أيوب</title>
      <ht:approx_traffic>200+</ht:approx_traffic>
      <pubDate>Wed, 30 Dec 2026 10:00:00 GMT</pubDate>
      <link>https://trends.google.com/trending/rss?geo=EG</link>
      <ht:news_item>
        <ht:news_item_title>قصة صبر أيوب تتصدر البحث</ht:news_item_title>
        <ht:news_item_url>https://example.org/a</ht:news_item_url>
      </ht:news_item>
    </item>
    <item>
      <title>الهجرة إلى الحبشة</title>
      <ht:approx_traffic>100+</ht:approx_traffic>
      <pubDate>Wed, 30 Dec 2026 09:00:00 GMT</pubDate>
      <ht:news_item>
        <ht:news_item_title>الهجرة إلى الحبشة في المناهج</ht:news_item_title>
        <ht:news_item_url>https://example.org/b</ht:news_item_url>
      </ht:news_item>
    </item>
    <item>
      <ht:approx_traffic>50+</ht:approx_traffic>
    </item>
  </channel>
</rss>
"""


def quiet(*a, **k):
    pass


class FakeHttp:
    class _Response:
        def __init__(self, code, text):
            self.status_code = code
            self.text = text

    def __init__(self, code=200, text=FEED, boom=None):
        self.code = code
        self.text = text
        self.boom = boom
        self.params = None
        self.calls = 0

    def get(self, url, params=None, timeout=None, **k):
        self.calls += 1
        self.params = params
        if self.boom:
            raise self.boom
        return self._Response(self.code, self.text)


class ParseTests(unittest.TestCase):
    def test_two_items_come_back_normalized(self):
        items = trends.parse(FEED)
        self.assertEqual(len(items), 2)
        first = items[0]
        self.assertEqual(first["title"], "صبر أيوب")
        self.assertEqual(first["traffic"], "200+")
        self.assertEqual(first["news_title"], "قصة صبر أيوب تتصدر البحث")
        self.assertEqual(first["news_url"], "https://example.org/a")
        self.assertEqual(first["pub_date"], "Wed, 30 Dec 2026 10:00:00 GMT")

    def test_an_item_without_a_title_is_dropped(self):
        self.assertEqual(len(trends.parse(FEED)), 2)

    def test_the_limit_is_respected(self):
        self.assertEqual(len(trends.parse(FEED, limit=1)), 1)

    def test_broken_xml_is_an_empty_list(self):
        self.assertEqual(trends.parse("<rss><channel>"), [])

    def test_empty_text_is_an_empty_list(self):
        self.assertEqual(trends.parse(""), [])


class TrendingTests(unittest.TestCase):
    def test_the_geo_is_sent(self):
        http = FakeHttp()
        trends.trending(geo="eg", http=http, log=quiet)
        self.assertEqual(http.params["geo"], "EG")

    def test_a_non_200_is_an_empty_list(self):
        self.assertEqual(trends.trending(http=FakeHttp(code=503), log=quiet), [])

    def test_a_network_error_is_an_empty_list(self):
        http = FakeHttp(boom=RuntimeError("boom"))
        self.assertEqual(trends.trending(http=http, log=quiet), [])

    def test_a_feed_without_items_is_an_empty_list(self):
        http = FakeHttp(text="<rss><channel></channel></rss>")
        self.assertEqual(trends.trending(http=http, log=quiet), [])


class SuggestTests(unittest.TestCase):
    def test_a_matching_topic_is_reported(self):
        items = trends.parse(FEED)
        out = trends.suggest(["الصبر"], items=items, log=quiet)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["topic"], "الصبر")
        self.assertEqual(out[0]["trend"], "صبر أيوب")

    def test_a_topic_without_a_trend_is_not_reported(self):
        items = trends.parse(FEED)
        self.assertEqual(trends.suggest(["كرة القدم"], items=items, log=quiet), [])

    def test_no_topics_is_no_work(self):
        self.assertEqual(trends.suggest([], items=trends.parse(FEED), log=quiet), [])


if __name__ == "__main__":
    unittest.main()
