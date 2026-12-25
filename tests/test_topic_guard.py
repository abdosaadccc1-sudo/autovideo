"""بوابة الموضوع: موضوع مالوش مقال ويكيبيديا مطابق مايتبنيش.

الحالة اللي كشفتها: موضوع «الرحى اليدوية لصفية بنت حيي» رجّع مقالات مكة
والطائف، فالتدقيق قال «مفيش دليل» على كل حاجة، والفيديو اتبنى برضه.
"""
import unittest

from autovideo.errors import PermanentError
from autovideo.script import factcheck

TOPIC = "الرحى اليدوية لصفية بنت حيي (Safiyya bint Huyayy Hand Mill)"
WRONG = [{"title": "مكة", "extract": "م" * 1200, "fullurl": "u1"}]
RIGHT = [{"title": "صفية بنت حيي بن أخطب",
          "extract": "صفية بنت حيي بن أخطب بن سعد، من نساء النبي محمد.",
          "fullurl": "u3"}]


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
                http=_Http({("ar", "الرحى اليدوية لصفية بنت حيي"): WRONG}),
                log=logs.append)
        self.assertIn("TOPIC GUARD", str(ctx.exception))
        self.assertTrue(any("الرحى اليدوية لصفية بنت حيي" in l for l in logs), logs)
        self.assertTrue(any("مكة" in l for l in logs), logs)

    def test_a_matching_article_lets_the_topic_through(self):
        out = factcheck.topic_guard(
            TOPIC, http=_Http({("ar", "لصفية بنت حيي"): RIGHT}),
            log=lambda *a: None)
        self.assertEqual(out[0]["title"], "صفية بنت حيي بن أخطب")

    def test_the_refusal_names_what_it_searched(self):
        with self.assertRaises(PermanentError) as ctx:
            factcheck.topic_guard(TOPIC, http=_Http({}), log=lambda *a: None)
        self.assertIn("TOPIC GUARD", str(ctx.exception))
        self.assertIn("البحث", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
