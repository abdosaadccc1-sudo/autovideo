"""اختيار المقال: الجملة الوصفية الكاملة بترجع مقالات غلط.

المدقق بياخد نص ويكيبيديا على إنه دليل. لو البحث رجّع مقال عن مكة لمقال عن
رحى صفية، التدقيق بيقول «مفيش دليل» على كل حاجة - وده اللي حصل في #97:
16 ادعاء من 21 رجعوا low والنص ما اتغيرش.
"""
import unittest

from autovideo.script import factcheck

TOPIC = "الرحى اليدوية لصفية بنت حيي (Safiyya bint Huyayy Hand Mill)"
WRONG = [{"title": "مكة", "extract": "م" * 1200, "fullurl": "u1"},
         {"title": "الطائف", "extract": "ط" * 900, "fullurl": "u2"}]
RIGHT = [{"title": "صفية بنت حيي بن أخطب",
          "extract": "صفية بنت حيي بن أخطب بن سعد بن ثعلبة، من نساء النبي محمد ﷺ.",
          "fullurl": "u3"}]
SUFFIX = ("ar", "لصفية بنت حيي")


class _Resp:
    def __init__(self, pages):
        self._pages = pages

    def raise_for_status(self):
        return None

    def json(self):
        return {"query": {"pages": {str(i): dict(p, index=i)
                                    for i, p in enumerate(self._pages)}}}


class _Http:
    def __init__(self, table):
        self.table = table
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        lang = url.split("//")[1].split(".")[0]
        q = (params or {}).get("gsrsearch")
        self.calls.append((lang, q))
        return _Resp(self.table.get((lang, q), []))


class LookupTests(unittest.TestCase):
    def test_it_searches_the_title_not_only_the_whole_phrase(self):
        http = _Http({("ar", "الرحى اليدوية لصفية بنت حيي"): WRONG, SUFFIX: RIGHT})
        out = factcheck.wiki_context(TOPIC, http=http, log=lambda *a: None)
        self.assertTrue(out, http.calls)
        self.assertEqual(out[0]["title"], "صفية بنت حيي بن أخطب")
        self.assertNotEqual(out[0]["query"], "الرحى اليدوية لصفية بنت حيي")

    def test_a_wrong_article_is_skipped_even_when_it_is_long(self):
        http = _Http({("ar", "الرحى اليدوية لصفية بنت حيي"): WRONG})
        self.assertEqual(factcheck.wiki_context(TOPIC, http=http, log=lambda *a: None), [])

    def test_a_short_extract_is_accepted_when_the_title_matches(self):
        short = [{"title": "صفية بنت حيي بن أخطب",
                  "extract": "صفية بنت حيي بن أخطب بن سعد، من نساء النبي محمد ﷺ.", "fullurl": "u"}]
        self.assertLess(len(short[0]["extract"]), 200)
        http = _Http({SUFFIX: short})
        out = factcheck.wiki_context(TOPIC, http=http, log=lambda *a: None)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title"], "صفية بنت حيي بن أخطب")

    def test_an_empty_lookup_returns_nothing_so_the_topic_guard_can_refuse(self):
        self.assertEqual(factcheck.wiki_context(TOPIC, http=_Http({}),
                                                log=lambda *a: None), [])

    def test_the_log_says_what_it_searched_and_what_it_got(self):
        logs = []
        factcheck.wiki_context(TOPIC, http=_Http({SUFFIX: RIGHT}), log=logs.append)
        self.assertTrue(any("search" in line for line in logs), logs)
        self.assertTrue(any("صفية" in line for line in logs), logs)


if __name__ == "__main__":
    unittest.main()
