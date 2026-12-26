"""بوابة الموضوع: موضوع من غير مقال ويكيبيديا مطابق مايوقفش البناء.

قرار صاحب المشروع (ديسمبر ٢٠٢٦): الفشل الوحيد اللي يوقف البناء هو حاجة
تخص الأمان الشرعي. موضوع مش موثّق بيتسجل تحذير في اللوج والبناء بيكمل،
لأن فيديو أقل جودة بينشر أحسن من يوم فاضي. البوابة الصارمة اختيارية
بمفتاح topic_guard_strict.

الحالة اللي كشفت مطابقة العنوان: «سر السفينة المجهولة في فتوحات الأندلس»
عدّى على مقال «الدولة الأموية في الأندلس» لمجرد كلمة «الأندلس».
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
STRICT = {"topic_guard_strict": True}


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
    def test_an_unverified_topic_warns_and_lets_the_build_continue(self):
        logs = []
        out = factcheck.topic_guard(
            TOPIC, http=_Http({("ar", "سجود السهو في الصلاة"): WRONG}),
            log=logs.append)
        self.assertEqual(out, [])
        self.assertTrue(any("TOPIC GUARD: warning" in l for l in logs), logs)

    def test_strict_mode_still_refuses(self):
        with self.assertRaises(PermanentError) as ctx:
            factcheck.topic_guard(
                TOPIC, cfg=STRICT,
                http=_Http({("ar", "سجود السهو في الصلاة"): WRONG}),
                log=lambda *a: None)
        self.assertIn("TOPIC GUARD", str(ctx.exception))

    def test_a_matching_article_lets_the_topic_through(self):
        out = factcheck.topic_guard(
            TOPIC, http=_Http({("ar", "سجود السهو"): RIGHT}),
            log=lambda *a: None)
        self.assertEqual(out[0]["title"], "سجود السهو")

    def test_the_warning_names_what_it_searched(self):
        logs = []
        factcheck.topic_guard(TOPIC, http=_Http({}), log=logs.append)
        self.assertTrue(any("TOPIC GUARD: warning" in l and "البحث" in l
                            for l in logs), logs)

    def test_a_lookup_that_never_answered_is_not_no_article(self):
        # HTTPError على كل الاستعلامات = «مش قادر أسأل»، مش «مفيش مقال».
        class _Boom:
            def get(self, *a, **k):
                raise OSError("HTTPError 503")
        logs = []
        out = factcheck.topic_guard(TOPIC, http=_Boom(), log=logs.append)
        self.assertEqual(out, [])
        self.assertTrue(any("TOPIC GUARD: skipped" in l for l in logs), logs)

    def test_the_ship_topic_is_refused_in_strict_mode(self):
        table = {("ar", "سر السفينة المجهولة في فتوحات الأندلس"): ANDALUS,
                 ("ar", "سر السفينة المجهولة"): ANDALUS,
                 ("ar", "سر السفينة"): ANDALUS}
        with self.assertRaises(PermanentError) as ctx:
            factcheck.topic_guard(SHIP, cfg=STRICT, http=_Http(table),
                                  log=lambda *a: None)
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
