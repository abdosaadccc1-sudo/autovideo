#!/usr/bin/env python3
"""script/corpus.py: نص القرآن بالبصمة والأحاديث الموثقة اللي الحارس بيتحقق بيها."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.errors import PermanentError
from autovideo.script import corpus, quran_corpus, religious

REAL_QURAN = corpus.find_quran()
HAVE_QURAN = bool(REAL_QURAN)
MISSING = "the Quran text is not present - run python -m autovideo.script.corpus --fetch"
REAL_HADITH = corpus.HADITH_FILE
AYAH_QUOTE = "قال تعالى: ﴿إنا أعطيناك الكوثر﴾ سورة الكوثر 1."


def tampered_copy(dest):
    """نسخة من نص القرآن فيها بايت متغير: البصمة لازم ترفضها."""
    shutil.copyfile(REAL_QURAN, dest)
    with open(dest, "r+b") as f:
        f.seek(1000)
        b = f.read(1)
        f.seek(1000)
        f.write(bytes([b[0] ^ 0x01]))
    return dest


def synthetic_ayahs(**override):
    """مصحف مصطنع بالعدد الصح، عشان نختبر شروط الفحص واحدة واحدة."""
    out = {}
    for sura in range(1, 115):
        for aya in range(1, religious.SURAH_AYAT[sura - 1] + 1):
            out["%d:%d" % (sura, aya)] = "نص"
    out["1:1"] = corpus.BASMALA_1_1
    out["2:255"] = corpus.OPENING_2_255 + " وبقية الآية"
    out.update(override)
    return out


@unittest.skipUnless(HAVE_QURAN, MISSING)
class QuranCorpusTests(unittest.TestCase):
    def setUp(self):
        corpus.reset_cache()

    def tearDown(self):
        corpus.reset_cache()

    def test_the_bundled_file_matches_the_pinned_sha256(self):
        with open(REAL_QURAN, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), corpus.QURAN_SHA256)

    def test_the_loader_returns_the_full_mushaf(self):
        text = corpus.load_quran()
        self.assertEqual(len(text), 6236)
        self.assertEqual(sorted({int(k.split(":")[0]) for k in text}), list(range(1, 115)))

    def test_the_first_ayah_is_the_basmala(self):
        self.assertEqual(corpus.load_quran()["1:1"], corpus.BASMALA_1_1)

    def test_ayat_al_kursi_opens_with_the_known_line(self):
        self.assertTrue(corpus.load_quran()["2:255"].startswith(corpus.OPENING_2_255))

    def test_the_ayah_counts_match_the_guard_index(self):
        counts = {}
        for key in corpus.load_quran():
            sura = int(key.split(":")[0])
            counts[sura] = counts.get(sura, 0) + 1
        self.assertEqual([counts[i] for i in range(1, 115)], list(religious.SURAH_AYAT))

    def test_the_basmala_before_a_first_ayah_is_not_part_of_it(self):
        text = corpus.load_quran()
        self.assertEqual(corpus.match_norm(text["108:1"]),
                         corpus.match_norm("إنا أعطيناك الكوثر"))
        self.assertNotIn(corpus.BASMALA_1_1, text["108:1"])
        self.assertEqual(text["1:1"], corpus.BASMALA_1_1)      # الفاتحة: البسملة آية
        self.assertNotIn(corpus.BASMALA_1_1, text["9:1"])      # التوبة: مفيش بسملة

    def test_a_verse_that_mentions_the_basmala_keeps_it(self):
        self.assertIn("بِسْمِ", corpus.load_quran()["27:30"])

    def test_the_match_normalisation_handles_the_alef_forms(self):
        self.assertEqual(corpus.match_norm("هَٰذَا"), corpus.match_norm("هذا"))
        self.assertEqual(corpus.match_norm("أَعْطَيْنَٰكَ"), corpus.match_norm("أعطيناك"))
        self.assertEqual(corpus.match_norm("ٱلرَّحْمَٰنِ"), corpus.match_norm("الرحمن"))

    def test_loading_touches_no_network(self):
        def boom(*a, **k):
            raise AssertionError("the loader must not open the network")
        old = corpus.urllib.request.urlopen
        corpus.urllib.request.urlopen = boom
        try:
            self.assertEqual(len(corpus.load_quran()), 6236)
        finally:
            corpus.urllib.request.urlopen = old

    def test_a_tampered_file_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            path = tampered_copy(os.path.join(d, "quran.txt"))
            self.assertEqual(corpus.load_quran(path), {})
            self.assertIn("sha256 mismatch", corpus.quran_reason(path))

    def test_a_missing_file_is_refused(self):
        path = os.path.join(tempfile.gettempdir(), "no-such-quran-%d.txt" % os.getpid())
        self.assertEqual(corpus.load_quran(path), {})
        self.assertIn("missing", corpus.quran_reason(path))

    def test_the_self_check_accepts_the_real_shape(self):
        self.assertEqual(corpus.self_check(synthetic_ayahs()), "")

    def test_the_self_check_names_a_wrong_ayah_count(self):
        self.assertIn("expected 6236", corpus.self_check({"1:1": corpus.BASMALA_1_1}))

    def test_the_self_check_names_a_wrong_basmala(self):
        self.assertEqual(corpus.self_check(synthetic_ayahs(**{"1:1": "كلام"})),
                         "1:1 is not the basmala line")

    def test_the_self_check_names_a_wrong_ayat_al_kursi_opening(self):
        self.assertEqual(corpus.self_check(synthetic_ayahs(**{"2:255": "كلام"})),
                         "2:255 does not open with the known line")

    def test_a_duplicate_ayah_line_is_refused(self):
        ayahs, why = corpus.parse_ayahs("1|1|أ\n1|1|ب")
        self.assertEqual(ayahs, {})
        self.assertIn("duplicate ayah 1:1", why)

    def test_the_copyright_block_is_not_read_as_ayahs(self):
        ayahs, why = corpus.parse_ayahs("# تعليق\n\n1|1|أ\n")
        self.assertEqual(why, "")
        self.assertEqual(ayahs, {"1:1": "أ"})


@unittest.skipUnless(HAVE_QURAN, MISSING)
class FetchTests(unittest.TestCase):
    def setUp(self):
        corpus.reset_cache()

    def tearDown(self):
        corpus.reset_cache()

    @staticmethod
    def opener_for(payload):
        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.close()
                return False
        return lambda req, timeout=None: Resp(payload)

    def test_a_download_that_does_not_match_the_hash_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "quran.txt")
            with self.assertRaises(PermanentError):
                corpus.fetch(path=path, opener=self.opener_for("مش القرآن".encode("utf-8")))
            self.assertFalse(os.path.exists(path))

    def test_a_verified_download_is_written_and_loaded(self):
        with open(REAL_QURAN, "rb") as f:
            raw = f.read()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "quran.txt")
            self.assertEqual(corpus.fetch(path=path, opener=self.opener_for(raw)), len(raw))
            self.assertEqual(len(corpus.load_quran(path)), 6236)


class HadithCorpusTests(unittest.TestCase):
    def _entries(self):
        with open(REAL_HADITH, encoding="utf-8") as f:
            data = json.load(f)
        return {k: v for k, v in data.items() if not k.startswith("_")}

    def test_every_entry_carries_its_collection_number_text_match_and_source(self):
        entries = self._entries()
        self.assertGreaterEqual(len(entries), 10)
        for key, e in entries.items():
            self.assertIn(e.get("collection"), ("صحيح البخاري", "صحيح مسلم"), key)
            self.assertIsInstance(e.get("number"), int)
            self.assertTrue(e.get("text"), key)
            self.assertTrue(e.get("match"), key)
            self.assertIn(str(e["number"]), e.get("source") or "", key)

    def test_the_match_phrase_is_inside_its_text(self):
        for key, e in self._entries().items():
            self.assertIn(corpus._flat(e["match"]), corpus._flat(e["text"]), key)

    def test_an_entry_without_a_source_is_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hadith.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"good": {"collection": "صحيح مسلم", "number": 55,
                                    "text": "الدين النصيحة", "match": "الدين النصيحة",
                                    "source": "صحيح مسلم 55"},
                           "no-source": {"collection": "صحيح مسلم", "number": 55,
                                         "text": "الدين النصيحة", "match": "الدين النصيحة"}}, f,
                          ensure_ascii=False)
            self.assertEqual(list(corpus.load_hadith(path)), ["good"])

    def test_an_entry_whose_phrase_is_not_in_its_text_is_dropped(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hadith.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"mismatch": {"collection": "صحيح مسلم", "number": 55,
                                        "text": "الدين النصيحة", "match": "من غشنا فليس منا",
                                        "source": "صحيح مسلم 55"}}, f, ensure_ascii=False)
            self.assertEqual(corpus.load_hadith(path), {})

    def test_a_missing_or_empty_list_is_fail_closed(self):
        self.assertEqual(corpus.load_hadith("/no/such/hadith.json"), {})

    def test_the_guard_accepts_a_corpus_hadith(self):
        self.assertEqual(religious.issues_in_texts(
            ["قال رسول الله ﷺ: خيركم من تعلم القرآن وعلمه، رواه البخاري."]), [])

    def test_the_guard_drops_a_hadith_that_is_not_in_the_corpus(self):
        issues = religious.issues_in_texts(
            ["قال رسول الله ﷺ: من صلى الفجر فهو في ذمة الله، رواه البخاري."])
        self.assertEqual(issues[0]["kind"], "hadith_unverified")


class FailClosedIntegrationTests(unittest.TestCase):
    """نص القرآن مش موثوق: الحارس بيفضل مقفول على لفظ الآية.

    الحارس بيقرا من `quran_corpus` مش من `corpus`، والاختبار القديم كان
    بيستبدل `corpus.QURAN_FILE` فماكانش بيأثر فيه أصلًا: محليًا (وفيه كاش
    قرآن) كان بيقرا الكوربس الحقيقي ويفشل، وفي CI كان بيتخطى لغياب الكاش.
    هنا بنتحكم في مصدر الكوربس مباشرة، فالنتيجة واحدة في أي بيئة.
    """

    def setUp(self):
        self._patch = mock.patch.object(quran_corpus, "load",
                                        lambda *a, **k: None)
        self._patch.start()
        self.addCleanup(self._patch.stop)

    def test_no_corpus_keeps_the_guard_closed_on_ayahs(self):
        issues = religious.issues_in_texts([AYAH_QUOTE])
        self.assertEqual(issues[0]["kind"], "verse_unverified")
        self.assertIn("no Quran text bundled", issues[0]["why"])

    def test_every_sentence_gets_the_same_closed_verdict(self):
        issues = religious.issues_in_texts([AYAH_QUOTE, AYAH_QUOTE, AYAH_QUOTE])
        self.assertEqual(len(issues), 3)
        self.assertEqual({i["kind"] for i in issues}, {"verse_unverified"})

    def test_a_good_corpus_lets_a_correct_ayah_through(self):
        class _Fake:
            def ayah(self, sura, aya):
                if (int(sura), int(aya)) == (108, 1):
                    return "إِنَّا أَعْطَيْنَاكَ الْكَوْثَرَ"
                return None

        with mock.patch.object(quran_corpus, "load", lambda *a, **k: _Fake()):
            self.assertEqual(religious.issues_in_texts([AYAH_QUOTE]), [])

    def test_a_wrong_ayah_is_still_caught_with_a_good_corpus(self):
        class _Fake:
            def ayah(self, sura, aya):
                if (int(sura), int(aya)) == (108, 1):
                    return "إِنَّا أَعْطَيْنَاكَ الْكَوْثَرَ"
                return None

        with mock.patch.object(quran_corpus, "load", lambda *a, **k: _Fake()):
            issues = religious.issues_in_texts(
                ["قال تعالى: ﴿إنا أعطيناك الكوثر﴾ سورة الكوثر 2."])
        self.assertEqual(issues[0]["kind"], "verse")


if __name__ == "__main__":
    unittest.main(verbosity=2)
