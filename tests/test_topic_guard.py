"""بوابة الموضوع: موضوع مالوش مقال ويكيبيديا مطابق مايتبنيش.

الحالة الأولى: موضوع «الرحى اليدوية لصفية بنت حيي» رجّع مقالات مكة والطائف،
فالتدقيق قال «مفيش دليل» على كل حاجة، والفيديو اتبنى برضه.

الحالة التانية اللي كشفت الإصلاح الأول: «سر السفينة المجهولة في فتوحات
الأندلس» عدّى على مقال «الدولة الأموية في الأندلس» لمجرد كلمة «الأندلس».
البوابة بقت تطلب أول كلمة معنى في الموضوع، مش أي كلمة مشتركة.
"""
import unittest

from autovideo.errors import PermanentError
from autovideo.script import factcheck

TOPIC = "سجود السهو في الصلاة (Sahw prostration)"
SHIP = "سر السفينة المجهولة في فتوحات الأندلس (The Mystery Ship of Andalusian Conquests)"
WRONG = [{"title": "مكة", "extract": "م" * 1200, "fullurl": "u1"}]
RIGHT = [{"title": "سجود السهو",
          "extract": "سجود السهو هو ما يفعله المصلي إذا نسي ركنا أو واجبا في صلاته.",
          "fullurl": "u3"}]
ANDALUS = [{"title": "الدولة الأموية في الأندلس",
            "extract": "الدولة الأموية في الأندلس قامت سنة 138 هـ واستمرت قرونا.",
            "fullurl": "u9"}]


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

    def get(self, url, params=None, headers=None, timeout=None):
        lang = url.split("//")[1].split(".")[0]
        return _Resp(self.table.get((lang, (params or {}).get("gsrsearch")), []))


class TopicGuardTests(unittest.TestCase):
    def test_a_topic_with_no_matching_article_is_refused(self):
        logs = []
        with self.assertRaises(PermanentError) as ctx:
            factcheck.topic_guard(
                TOPIC,
                http=_Http({("ar", "سجود السهو في الصلاة"): WRONG}),
                log=logs.append)
        self.assertIn("TOPIC GUARD", str(ctx.exception))
        self.assertTrue(any("سجود السهو" in l for l in logs), logs)
        self.assertTrue(any("مكة" in l for l in logs), logs)

    def test_a_matching_article_lets_the_topic_through(self):
        out = factcheck.topic_guard(
            TOPIC, http=_Http({("ar", "سجود السهو"): RIGHT}),
            log=lambda *a: None)
        self.assertEqual(out[0]["title"], "سجود السهو")

    def test_the_refusal_names_what_it_searched(self):
        with self.assertRaises(PermanentError) as ctx:
            factcheck.topic_guard(TOPIC, http=_Http({}), log=lambda *a: None)
        self.assertIn("TOPIC GUARD", str(ctx.exception))
        self.assertIn("البحث", str(ctx.exception))

    def test_the_ship_topic_is_refused_even_though_the_article_shares_a_place(self):
        # «الأندلس» في العنوانين، لكن المقال عن الدولة الأموية والموضوع عن سفينة
        table = {("ar", "سر السفينة المجهولة في فتوحات الأندلس"): ANDALUS,
                 ("ar", "سر السفينة المجهولة"): ANDALUS,
                 ("ar", "سر السفينة"): ANDALUS}
        with self.assertRaises(PermanentError) as ctx:
            factcheck.topic_guard(SHIP, http=_Http(table), log=lambda *a: None)
        self.assertIn("TOPIC GUARD", str(ctx.exception))

    def test_a_single_word_topic_still_passes(self):
        out = factcheck.topic_guard(
            "الأهرامات (Egyptian pyramids)",
            http=_Http({("ar", "الأهرامات"): [
                {"title": "أهرامات الجيزة", "extract": "ن" * 300, "fullurl": "u"}]}),
            log=lambda *a: None)
        self.assertEqual(out[0]["title"], "أهرامات الجيزة")


if __name__ == "__main__":
    unittest.main()
