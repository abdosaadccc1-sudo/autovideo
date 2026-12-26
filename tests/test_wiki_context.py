"""اختيار المقال: العنوان الحقيقي هو اللي فيه أول كلمة في الموضوع.

المدقق بياخد نص ويكيبيديا على إنه دليل. لو البحث رجّع مقال عن مكة لمقال عن
رحى صفية، التدقيق بيقول «مفيش دليل» على كل حاجة - وده اللي حصل في #97:
16 ادعاء من 21 رجعوا low والنص ما اتغيرش.

والقاعدة بعد الإصلاح: العنوان لازم يحتوي أول كلمة معنى في الموضوع (موضوع
الفيديو نفسه)، مش أي كلمة مشتركة. «الأندلس» لوحدها مش دليل.
"""
import unittest

from autovideo.script import factcheck

TOPIC = "سجود السهو في الصلاة (Sahw prostration)"
SHIP = "سر السفينة المجهولة في فتوحات الأندلس (The Mystery Ship of Andalusian Conquests)"
WRONG = [{"title": "مكة", "extract": "م" * 1200, "fullurl": "u1"},
         {"title": "الطائف", "extract": "ط" * 900, "fullurl": "u2"}]
RIGHT = [{"title": "سجود السهو",
          "extract": "سجود السهو هو ما يفعله المصلي إذا نسي ركنا أو واجبا في صلاته.",
          "fullurl": "u3"}]
ANDALUS = [{"title": "الدولة الأموية في الأندلس",
            "extract": "الدولة الأموية في الأندلس قامت سنة 138 هـ واستمرت قرونا.",
            "fullurl": "u9"}]
PREFIX = ("ar", "سجود السهو")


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
    def test_it_searches_a_shorter_phrase_than_the_whole_topic(self):
        http = _Http({("ar", "سجود السهو في الصلاة"): WRONG, PREFIX: RIGHT})
        out = factcheck.wiki_context(TOPIC, http=http, log=lambda *a: None)
        self.assertTrue(out, http.calls)
        self.assertEqual(out[0]["title"], "سجود السهو")
        self.assertNotEqual(out[0]["query"], "سجود السهو في الصلاة")

    def test_a_wrong_article_is_skipped_even_when_it_is_long(self):
        http = _Http({("ar", "سجود السهو في الصلاة"): WRONG})
        self.assertEqual(factcheck.wiki_context(TOPIC, http=http, log=lambda *a: None), [])

    def test_a_title_that_shares_only_a_place_word_is_not_a_match(self):
        http = _Http({("ar", "سر السفينة المجهولة في فتوحات الأندلس"): ANDALUS,
                      ("ar", "سر السفينة المجهولة"): ANDALUS,
                      ("ar", "سر السفينة"): ANDALUS})
        self.assertEqual(factcheck.wiki_context(SHIP, http=http, log=lambda *a: None), [])

    def test_a_short_extract_is_accepted_when_the_title_matches(self):
        short = [{"title": "سجود السهو",
                  "extract": "سجود السهو هو ما يفعله المصلي إذا نسي ركنا أو واجبا.",
                  "fullurl": "u"}]
        self.assertLess(len(short[0]["extract"]), 200)
        http = _Http({PREFIX: short})
        out = factcheck.wiki_context(TOPIC, http=http, log=lambda *a: None)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title"], "سجود السهو")

    def test_a_single_word_topic_matches_its_article(self):
        out = factcheck.wiki_context(
            "الأهرامات (Egyptian pyramids)",
            http=_Http({("ar", "الأهرامات"): [
                {"title": "أهرامات الجيزة", "extract": "ن" * 300, "fullurl": "u"}]}),
            log=lambda *a: None)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title"], "أهرامات الجيزة")

    def test_an_empty_lookup_returns_nothing_so_the_topic_guard_can_refuse(self):
        self.assertEqual(factcheck.wiki_context(TOPIC, http=_Http({}),
                                                log=lambda *a: None), [])

    def test_the_log_says_what_it_searched_and_what_it_got(self):
        logs = []
        factcheck.wiki_context(TOPIC, http=_Http({PREFIX: RIGHT}), log=logs.append)
        self.assertTrue(any("search" in line for line in logs), logs)
        self.assertTrue(any("سجود" in line for line in logs), logs)


if __name__ == "__main__":
    unittest.main()
