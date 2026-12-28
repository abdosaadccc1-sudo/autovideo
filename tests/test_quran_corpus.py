#!/usr/bin/env python3
"""نص القرآن: التنزيل والتحقق والفحص الذاتي، وربطه بمسار فحص الآيات.

القاعدة: مفيش نص موثوق = الحارس بيرجع للفحص القديم (اسم سورة + رقم) ويفضل
fail-closed، ومفيش استثناء ومفيش تعطيل للفحص.
"""
import io
import json
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.script import quran_corpus, religious

TOTAL = quran_corpus.AYA_COUNT


def _fixture():
    """نص مصغّر بالعدد الحقيقي: 114 سورة، 6236 آية، وأول آية وآية الكرسي صح."""
    suras = {}
    ayat = {}
    per = [7, 286] + [1] * 112
    left = TOTAL - sum(per)
    per[2] += left
    n = 1
    for idx, count in enumerate(per, start=1):
        suras[idx] = {"name": "سورة%d" % idx, "ayas": count}
        for a in range(1, count + 1):
            ayat[(idx, a)] = "نص الآية %d من السورة %d" % (a, idx)
        n += 1
    suras[1]["name"] = "الفاتحة"
    suras[2]["name"] = "البقرة"
    ayat[(1, 1)] = "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ"
    ayat[(2, 255)] = ("ٱللَّهُ لَآ إِلَٰهَ إِلَّا هُوَ ٱلْحَىُّ ٱلْقَيُّومُ "
                      "لَا تَأْخُذُهُۥ سِنَةٌ وَلَا نَوْمٌ")
    return quran_corpus.Corpus(ayat, suras)


class Resp:
    def __init__(self, content=b"", code=200):
        self.content = content
        self.status_code = code
        self.text = content.decode("utf-8", "replace")


class FakeHttp:
    """بيرد بالبايتات من غير شبكة، وبيسجّل العناوين."""

    def __init__(self, text=b"", index=b""):
        self.bodies = {quran_corpus.TEXT_URL: text, quran_corpus.INDEX_URL: index}
        self.calls = []

    def get(self, url, **kw):
        self.calls.append(url)
        return Resp(self.bodies.get(url, b""))


def _good_payloads():
    suras = []
    per = [7, 286] + [1] * 112
    per[2] += TOTAL - sum(per)
    for idx, count in enumerate(per, start=1):
        name = {1: "الفاتحة", 2: "البقرة"}.get(idx, "سورة%d" % idx)
        suras.append('<sura index="%d" ayas="%d" name="%s" />' % (idx, count, name))
    index = ("<?xml version=\"1.0\"?><quran><suras>%s</suras></quran>"
             % "".join(suras)).encode("utf-8")
    lines = []
    for idx, count in enumerate(per, start=1):
        for a in range(1, count + 1):
            lines.append("%d|%d|نص الآية %d من السورة %d" % (idx, a, a, idx))
    lines[0] = "1|1|بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ"
    kursi = [i for i, l in enumerate(lines) if l.startswith("2|255|")][0]
    lines[kursi] = ("2|255|ٱللَّهُ لَآ إِلَٰهَ إِلَّا هُوَ ٱلْحَىُّ ٱلْقَيُّومُ "
                    "لَا تَأْخُذُهُۥ سِنَةٌ وَلَا نَوْمٌ")
    return ("\n".join(lines) + "\n").encode("utf-8"), index


class CorpusLoadTests(unittest.TestCase):
    def setUp(self):
        quran_corpus.reset()
        self.addCleanup(quran_corpus.reset)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = {"quran_corpus_dir": self.tmp.name}
        self.logs = []

    def test_a_good_download_is_verified_and_logged(self):
        text, index = _good_payloads()
        http = FakeHttp(text, index)
        with mock.patch.object(quran_corpus, "TEXT_SHA256",
                               quran_corpus._sha256(text)), \
                mock.patch.object(quran_corpus, "INDEX_SHA256",
                                  quran_corpus._sha256(index)):
            corpus = quran_corpus.load(self.cfg, http=http, log=self.logs.append)
        self.assertIsNotNone(corpus)
        self.assertEqual(len(corpus.ayat), TOTAL)
        self.assertIn("QURAN CORPUS: %d ayahs" % TOTAL, self.logs[0])
        self.assertEqual(corpus.sura_number("البقرة"), 2)
        self.assertIn("بِسْمِ ٱللَّهِ", corpus.ayah(1, 1))

    def test_a_bad_hash_refuses_the_corpus_and_says_so_once(self):
        text, index = _good_payloads()
        http = FakeHttp(text, index)
        with mock.patch.object(quran_corpus, "TEXT_SHA256", "0" * 64), \
                mock.patch.object(quran_corpus, "INDEX_SHA256",
                                  quran_corpus._sha256(index)):
            corpus = quran_corpus.load(self.cfg, http=http, log=self.logs.append)
        self.assertIsNone(corpus)
        self.assertEqual(len(self.logs), 1)
        self.assertIn("fail-closed", self.logs[0])

    def test_a_wrong_ayah_count_is_refused(self):
        text, index = _good_payloads()
        short = b"\n".join(text.splitlines()[:100]) + b"\n"
        http = FakeHttp(short, index)
        with mock.patch.object(quran_corpus, "TEXT_SHA256",
                               quran_corpus._sha256(short)), \
                mock.patch.object(quran_corpus, "INDEX_SHA256",
                                  quran_corpus._sha256(index)):
            corpus = quran_corpus.load(self.cfg, http=http, log=self.logs.append)
        self.assertIsNone(corpus)
        self.assertIn("ayah count", self.logs[0])

    def test_a_wrong_2_255_opening_is_refused(self):
        text, index = _good_payloads()
        bad = text.replace("ٱللَّهُ لَآ إِلَٰهَ".encode("utf-8"), b"XX")
        http = FakeHttp(bad, index)
        with mock.patch.object(quran_corpus, "TEXT_SHA256",
                               quran_corpus._sha256(bad)), \
                mock.patch.object(quran_corpus, "INDEX_SHA256",
                                  quran_corpus._sha256(index)):
            corpus = quran_corpus.load(self.cfg, http=http, log=self.logs.append)
        self.assertIsNone(corpus)
        self.assertIn("2:255", self.logs[0])

    def test_the_cache_is_used_on_the_next_load(self):
        text, index = _good_payloads()
        http = FakeHttp(text, index)
        with mock.patch.object(quran_corpus, "TEXT_SHA256",
                               quran_corpus._sha256(text)), \
                mock.patch.object(quran_corpus, "INDEX_SHA256",
                                  quran_corpus._sha256(index)):
            quran_corpus.load(self.cfg, http=http, log=lambda m: None)
            quran_corpus.reset()
            quran_corpus.load(self.cfg, http=http, log=lambda m: None)
        self.assertEqual(len(http.calls), 2, "تنزيل مرة واحدة بس، بعدها كاش")

    def test_an_offline_build_gets_no_corpus_and_no_exception(self):
        http = FakeHttp(b"", b"")
        http.get = mock.Mock(side_effect=OSError("no network"))
        corpus = quran_corpus.load(self.cfg, http=http, log=self.logs.append)
        self.assertIsNone(corpus)
        self.assertIn("fail-closed", self.logs[0])


class VerseCheckTests(unittest.TestCase):
    def setUp(self):
        quran_corpus.set_corpus(_fixture())
        self.addCleanup(quran_corpus.reset)

    def _kinds(self, sentence):
        return [i["kind"] for i in religious.issues_in_texts([sentence])]

    def test_a_matching_verse_passes(self):
        s = "قال تعالى ﴿الله لا إله إلا هو الحي القيوم﴾ سورة البقرة آية 255."
        self.assertEqual(self._kinds(s), [])

    def test_a_verse_that_is_not_in_the_cited_ayah_is_a_violation(self):
        s = "قال تعالى ﴿إن الله يحب الصابرين﴾ سورة البقرة آية 255."
        self.assertEqual(self._kinds(s), ["verse"])

    def test_a_verse_without_a_reference_is_still_a_violation(self):
        s = "قال تعالى ﴿إن الله يحب الصابرين﴾."
        self.assertEqual(self._kinds(s), ["verse"])

    def test_an_unknown_sura_is_a_violation(self):
        s = "قال تعالى ﴿إن الله يحب الصابرين﴾ سورة كذا آية 3."
        self.assertEqual(self._kinds(s), ["verse"])

    def test_without_a_corpus_the_verse_still_fails_closed(self):
        # قاعدة المستخدم (fix 3): أي آية لازم تطابق نص عندنا، ومن غير نص
        # موثوق المشهد بيتشال بدل ما يعدي. الاختبار الأصلي كان بيسيب الآية
        # تعدي هنا؛ غيّرناه عشان القاعدة دي، مش عشان الكود يبقى أسهل.
        quran_corpus.reset()
        with mock.patch.object(quran_corpus, "load", lambda *a, **k: None):
            s = "قال تعالى ﴿إن الله يحب الصابرين﴾ سورة البقرة آية 255."
            self.assertEqual(self._kinds(s), ["verse_unverified"],
                             "من غير نص موثوق المشهد بيتشال")

    def test_a_contiguous_five_word_quote_passes(self):
        # معظم السكربتات بتقتبس جزء من الآية، بشرط إنه متتالي.
        s = "قال تعالى ﴿الله لا إله إلا هو الحي القيوم﴾ سورة البقرة آية 255."
        self.assertEqual(self._kinds(s), [])

    def test_a_quote_whose_words_are_not_contiguous_fails(self):
        # الكلمات موجودة في الآية لكن مش ورا بعضها: مش اقتباس.
        s = "قال تعالى ﴿الله سِنَةٌ الحي﴾ سورة البقرة آية 255."
        self.assertEqual(self._kinds(s), ["verse"])

    def test_the_reason_names_the_reference(self):
        why = religious.verse_mismatch(
            "قال تعالى ﴿إن الله يحب الصابرين﴾ سورة البقرة آية 255.")
        self.assertIn("2:255", why)


class DaggerAlefTests(unittest.TestCase):
    """الألف الخنجرية (ٰ): الإملاء العادي بيكتبها ألف في كلمات، ومن غير ألف في غيرها."""

    def setUp(self):
        fixture = _fixture()
        ayat = dict(fixture.ayat)
        ayat[(1, 2)] = "ٱلْحَمْدُ لِلَّهِ رَبِّ ٱلْعَٰلَمِينَ"
        ayat[(2, 2)] = "ذَٰلِكَ ٱلْكِتَٰبُ لَا رَيْبَ فِيهِ"
        ayat[(2, 3)] = "ٱلَّذِينَ يُؤْمِنُونَ بِٱلْغَيْبِ وَيُقِيمُونَ ٱلصَّلَوٰةَ"
        ayat[(108, 1)] = "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ إِنَّآ أَعْطَيْنَٰكَ ٱلْكَوْثَرَ"
        quran_corpus.set_corpus(quran_corpus.Corpus(ayat, fixture.suras))
        self.addCleanup(quran_corpus.reset)

    def _kinds(self, sentence):
        return [i["kind"] for i in religious.issues_in_texts([sentence])]

    def test_a_first_ayah_written_without_the_basmala_matches(self):
        self.assertEqual(
            self._kinds("قال تعالى ﴿إنا أعطيناك الكوثر﴾ سورة الكوثر آية 1."), [])

    def test_a_word_the_mushaf_writes_with_a_dagger_alef_matches_a_full_alef(self):
        self.assertEqual(
            self._kinds("قال تعالى ﴿رب العالمين﴾ سورة الفاتحة آية 2."), [])

    def test_this_and_that_keep_their_plain_spelling(self):
        self.assertEqual(
            self._kinds("قال تعالى ﴿ذلك الكتاب﴾ سورة البقرة آية 2."), [])

    def test_the_prayer_word_written_with_a_full_alef_matches(self):
        self.assertEqual(
            self._kinds("قال تعالى ﴿ويقيمون الصلاة﴾ سورة البقرة آية 3."), [])

    def test_a_changed_word_still_fails(self):
        self.assertEqual(
            self._kinds("قال تعالى ﴿رب الجبال﴾ سورة الفاتحة آية 2."), ["verse"])

    def test_each_word_carries_its_two_forms(self):
        forms = quran_corpus.plain_forms("إِنَّآ أَعْطَيْنَٰكَ")
        self.assertEqual(forms[0], ("انا",))
        self.assertEqual(forms[1], ("اعطينك", "اعطيناك"))

    def test_a_quote_mixing_both_spellings_still_matches(self):
        self.assertTrue(quran_corpus.quote_in_ayah(
            "ذَٰلِكَ ٱلْكِتَٰبُ", ["ذلك", "الكتاب"]))


if __name__ == "__main__":
    unittest.main()
