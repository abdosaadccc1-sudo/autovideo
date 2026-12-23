#!/usr/bin/env python3
"""pipeline/pace.py: سرعة القراءة المقاسة، الوسيط، وأولوية الإعدادات.

السرعة صفة الصوت: كل قياس بيتخزن مع الصوت والسرعة اللي اتقاس عليهم، والتقدير
بياخد بس القياسات اللي على نفس الصوت ونفس السرعة.
"""
import json
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.pipeline import pace

# معاملات مثبتة في الاختبار عشان الحساب يبقى مستقل عن التعلّم من التاريخ
FIXED = {"length_model_coef": {"chars": 0.059, "words": 0.0, "stops": 0.87,
                               "commas": 0.07}}
VOICE = "ar-SA-HamedNeural"
CFG = {"tts_provider": "azure", "azure_voice": VOICE, "voice_rate": "-8%"}
OTHER = "en-US-AvaMultilingualNeural"


class PaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _seed(self, oldest_first, voice=VOICE, rate="-8%"):
        for v in oldest_first:
            pace.record(v, base=self.base, voice=voice, rate=rate)

    def test_no_measurements_falls_back_to_the_config_default(self):
        wpm, source, rows = pace.resolve({}, base=self.base)
        self.assertEqual((wpm, source), (100.0, "default"))
        self.assertEqual(rows, [])

    def test_the_model_sets_the_estimate_and_the_history_is_display(self):
        pace.record(93.0, base=self.base, voice=VOICE, rate="-8%")
        cfg = dict(CFG)
        lines = []
        wpm = pace.apply(cfg, base=self.base, log=lines.append)
        self.assertEqual(wpm, pace.model_wpm(base=self.base))
        self.assertEqual(cfg["voice_wpm"], wpm, "بتتكتب في الإعدادات لكل المراحل")
        self.assertIn("text model", lines[1])
        self.assertIn("93 wpm from 1 sample", lines[2], "التاريخ المقاس بيتطبع للمقارنة")

    def test_the_median_of_five_runs_is_used(self):
        self._seed([92.6, 93.0, 96.0, 98.6, 109.0])
        wpm, source, rows = pace.resolve(CFG, base=self.base)
        self.assertEqual(source, "median")
        self.assertEqual(wpm, 96.0)
        self.assertEqual(len(rows), 5)

    def test_one_odd_run_cannot_move_the_estimate(self):
        self._seed([93.0, 96.0, 99.0, 109.0])
        before = pace.median_wpm(base=self.base)
        pace.record(50.0, base=self.base, voice=VOICE, rate="-8%")
        after = pace.median_wpm(base=self.base)
        self.assertEqual(before, 97.5)
        self.assertLess(abs(after - before), 5.0, "تشغيل غريب واحد مايحركش الوسيط")

    def test_explicit_config_wins_over_the_stored_pace(self):
        self._seed([93.0, 96.0])
        cfg = dict(CFG, voice_wpm=99)
        wpm, source, _ = pace.resolve(cfg, base=self.base)
        self.assertEqual((wpm, source), (99.0, "config"))
        pace.apply(cfg, base=self.base, log=lambda m: None)
        self.assertEqual(cfg["voice_wpm"], 99, "القيمة المثبتة ماتتغيرش")

    def test_applying_twice_does_not_turn_the_median_into_a_pin(self):
        self._seed([93.0, 96.0])
        cfg = dict(CFG)
        pace.apply(cfg, base=self.base, log=lambda m: None)
        wpm, source, _ = pace.resolve(cfg, base=self.base)
        self.assertEqual(source, "median")

    def test_each_run_is_stored_with_its_date_and_voice(self):
        pace.record(95.5, base=self.base, when="2026-12-23T06:00:00",
                    voice=VOICE, rate="-8%")
        with open(pace.history_path(self.base), encoding="utf-8") as f:
            rows = json.load(f)
        self.assertEqual(rows[0], {"wpm": 95.5, "date": "2026-12-23T06:00:00",
                                   "voice": VOICE, "rate": "-8%"})

    def test_record_takes_the_voice_from_the_config(self):
        pace.record(87.0, base=self.base, cfg=CFG)
        self.assertEqual(pace.load(self.base)[0]["voice"], VOICE)
        self.assertEqual(pace.load(self.base)[0]["rate"], "-8%")

    def test_the_log_line_names_the_source(self):
        lines = []
        pace.apply({}, base=self.base, log=lines.append)
        self.assertIn("text model", lines[1])
        self.assertIn("no measured pace yet", lines[2])
        self._seed([93.0, 96.0, 99.0])
        lines.clear()
        pace.apply(dict(CFG), base=self.base, log=lines.append)
        self.assertEqual(lines[2], "PACE: 96 wpm from 3 samples (%s, -8%%)" % VOICE)
        lines.clear()
        pace.apply({"voice_wpm": 99}, base=self.base, log=lines.append)
        self.assertEqual(lines[0],
                         "PACE: 99 wpm (config voice_wpm pins it - the text model is off)")


class TextModelTests(unittest.TestCase):
    """التقدير من النص: حروف ونقط وفواصل، مش «كلمة في الدقيقة» واحدة."""

    def test_the_arithmetic_on_known_text(self):
        texts = ["ا" * 100 + ". " + "ب" * 50 + "،"]
        st = pace.text_stats(texts)
        self.assertEqual((st["chars"], st["words"], st["stops"], st["commas"]),
                         (153, 2, 1, 1), "الحروف بتتحسب زي ما الـTTS بيسجلها، بالمسافات")
        self.assertAlmostEqual(pace.text_secs(texts, dict(FIXED)),
                               0.059 * 153 + 0.87 + 0.07, places=3)

    def test_long_words_take_longer_than_short_ones(self):
        # بعد تركيب الموديل على عشرة تشغيلات، الكلمة بقت هي اللي شايلة معظم
        # الوقت (0.451 ثانية) والحرف بيضيف الباقي (0.0133)، فالكلمة الطويلة
        # بتطول أكتر من القصيرة بنسبة أصغر من الأول - بس بتبقى أطول فعلاً.
        short = [" ".join(["من"] * 20)]
        long_ = [" ".join(["استراتيجية"] * 20)]
        self.assertEqual(pace.text_stats(short)["words"],
                         pace.text_stats(long_)["words"])
        self.assertGreater(pace.text_secs(long_, {}), pace.text_secs(short, {}))
        # وبالمعاملات المثبتة القديمة الفرق لسه واضح: الحروف هي كل الحكاية
        self.assertGreater(pace.text_secs(long_, dict(FIXED)),
                           pace.text_secs(short, dict(FIXED)) * 1.5)

    def test_punctuation_costs_time(self):
        plain = [" ".join(["كلمة"] * 20)]
        stopped = [" ".join(["كلمة"] * 10) + ". " + " ".join(["كلمة"] * 10) + "."]
        self.assertGreater(pace.text_secs(stopped, dict(FIXED)),
                           pace.text_secs(plain, dict(FIXED)) + 1.5)

    def test_a_pinned_voice_wpm_wins(self):
        texts = [" ".join(["كلمة"] * 100)]
        self.assertAlmostEqual(pace.text_secs(texts, {"voice_wpm": 120}), 50.0, places=3)
        self.assertEqual(pace.secs_to_words(60, {"voice_wpm": 120}), 120)

    def test_the_word_target_comes_from_the_model(self):
        # 0.059×10.1 + 0.87×0.0625 + 0.07×0.0833 = 0.6561 ثانية للكلمة
        self.assertEqual(pace.secs_to_words(60, dict(FIXED)), 91)
        self.assertEqual(pace.secs_to_words(180, dict(FIXED)), 274)
        self.assertEqual(pace.secs_to_words(0, dict(FIXED)), 0)

    def test_the_coefficients_are_learned_from_a_measured_run(self):
        # البذرة = التشغيل #42: 3374 حرف، 22 نقطة، 216.8 ثانية مقاسة
        with tempfile.TemporaryDirectory() as base:
            coef, source = pace.fit({}, base=base)
            self.assertEqual(source, "seed")
            # البذرة = التشغيل #42: 3374 حرف، 333 كلمة، 22 نقطة، صفر فاصلة
            pred = (coef["chars"] * 3374 + coef["words"] * 333
                    + coef["stops"] * 22 + coef["commas"] * 0)
            self.assertAlmostEqual(pred, 216.8, delta=1.0)
            self.assertLess(coef["chars"], 0.104, "الافتراضي عالي، والتعلّم صحّحه")

    def test_a_real_run_in_the_history_beats_the_seed(self):
        with tempfile.TemporaryDirectory() as base:
            texts = [" ".join(["كلمة"] * 200)]
            pace.record(120.0, base=base, voice=VOICE, rate="-8%",
                        texts=texts, secs=100.0)
            coef, source = pace.fit(dict(CFG), base=base)
            self.assertEqual(source, "history")
            st = pace.text_stats(texts)
            pred = sum(coef[k] * st[k] for k in ("chars", "words", "stops", "commas"))
            self.assertAlmostEqual(pred, 100.0, delta=1.0)


class RefitTests(unittest.TestCase):
    """الموديل بعد التركيب على عشرة تشغيلات مقاسة (ar-SA-HamedNeural، -8%)."""

    # (حروف، كلمات، نقط، فواصل، ثواني مقاسة)
    ROWS = [
        (1202, 217, 10, 0, 117.5),     # #69
        (544, 94, 4, 1, 51.7),         # #68
        (3748, 370, 22, 21, 225.9),
        (3646, 373, 22, 25, 231.4),
        (2735, 291, 21, 1, 175.0),
        (2729, 303, 21, 19, 185.1),
        (3275, 340, 24, 22, 209.6),
        (3328, 354, 22, 19, 208.7),
        (2725, 339, 22, 0, 188.5),
        (2844, 306, 21, 24, 183.4),
    ]

    def _pred(self, coef, row):
        return sum(coef[k] * row[i] for i, k in
                   enumerate(("chars", "words", "stops", "commas")))

    def test_the_default_coefficients_describe_every_measured_run(self):
        worst = max(abs(self._pred(pace.COEF, r) - r[4]) for r in self.ROWS)
        self.assertLessEqual(worst, pace.COEF_RESIDUAL + 0.1)

    def test_the_old_three_term_model_was_the_bug(self):
        """حروف ونقط وفواصل بس (من غير كلمة) كانت بتضلّل النص القصير بـ32 ثانية."""
        old = {"chars": 0.04226, "words": 0.0, "stops": 3.47285, "commas": -0.30889}
        worst = max(abs(self._pred(old, r) - r[4]) for r in self.ROWS)
        self.assertGreater(worst, 20.0)

    def test_a_history_of_those_runs_fits_them_inside_five_seconds(self):
        with tempfile.TemporaryDirectory() as base:
            rows = [{"wpm": 100.0, "date": "2026-12-23", "voice": VOICE,
                     "rate": "-8%", "chars": float(c), "words": float(w),
                     "stops": float(st), "commas": float(cm), "secs": float(sc)}
                    for c, w, st, cm, sc in self.ROWS]
            with open(pace.history_path(base), "w", encoding="utf-8") as f:
                json.dump(rows, f)
            lines = []
            coef, source = pace.fit(dict(CFG), base=base, log=lines.append)
            self.assertEqual(source, "history")
            worst = max(abs(self._pred(coef, r) - r[4]) for r in self.ROWS)
            self.assertLess(worst, 5.0)
            self.assertTrue(any("fitted from 10 runs" in l for l in lines), lines)


class HistoryIsolationTests(unittest.TestCase):
    """التاريخ اللي بيتقرا لازم يكون اللي المتصل حدده، مش تاريخ الجهاز."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_measured_row_changes_the_estimate_only_in_its_own_base(self):
        cfg = dict(CFG)
        empty = pace.model_wpm(cfg, base=self.base)
        pace.record(93.6, base=self.base, voice=VOICE, rate="-8%",
                    texts=[" ".join(["كلمة"] * 200)], secs=183.4)
        measured = pace.model_wpm(cfg, base=self.base)
        self.assertNotEqual(measured, empty, "القياس في المجلد ده لازم يبان")
        # ومجلد تاني (فاضي) مايشوفش القياس ده
        other = tempfile.TemporaryDirectory()
        try:
            self.assertEqual(pace.model_wpm(cfg, base=other.name), empty)
            self.assertNotEqual(pace.secs_to_words(60, cfg, other.name),
                                pace.secs_to_words(60, cfg, self.base))
        finally:
            other.cleanup()


class VoicePaceTests(unittest.TestCase):
    """صوتين بسرعتين مختلفتين مايتخلطوش في متوسط واحد."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_two_voices_do_not_mix(self):
        pace.record(101.0, base=self.base, voice=OTHER, rate="+0%")
        pace.record(100.0, base=self.base, voice=OTHER, rate="+0%")
        pace.record(87.0, base=self.base, voice=VOICE, rate="-8%")
        wpm, source, rows = pace.resolve(dict(CFG), base=self.base)
        self.assertEqual((wpm, source), (87.0, "median"))
        self.assertEqual(len(rows), 1, "قياسات الصوت التاني ماتتحسبش")

    def test_a_voice_without_history_uses_the_latest_sample(self):
        pace.record(101.0, base=self.base, voice=OTHER, rate="+0%")
        lines = []
        cfg = dict(CFG)
        wpm = pace.apply(cfg, base=self.base, log=lines.append)
        self.assertEqual(wpm, pace.model_wpm(base=self.base),
                         "التقدير من الموديل مش من تاريخ صوت تاني")
        self.assertEqual(lines[2],
                         "PACE: no history for %s at -8%%, using 101 wpm from the "
                         "latest sample" % VOICE)

    def test_entries_without_a_voice_are_ignored(self):
        pace.record(60.0, base=self.base)          # قياس قديم بلا صوت
        pace.record(87.0, base=self.base, voice=VOICE, rate="-8%")
        wpm, source, rows = pace.resolve(dict(CFG), base=self.base)
        self.assertEqual((wpm, source), (87.0, "median"))
        self.assertEqual(len(rows), 1)

    def test_only_voiceless_history_falls_back_to_the_latest(self):
        pace.record(93.0, base=self.base)
        pace.record(96.0, base=self.base)
        wpm, source, _ = pace.resolve(dict(CFG), base=self.base)
        self.assertEqual((wpm, source), (96.0, "latest"))

    def test_the_rate_is_compared_normalised(self):
        pace.record(87.0, base=self.base, voice=VOICE, rate="-8")
        wpm, source, _ = pace.resolve(dict(CFG), base=self.base)
        self.assertEqual((wpm, source), (87.0, "median"))

    def test_a_different_rate_is_a_different_pace(self):
        pace.record(101.0, base=self.base, voice=VOICE, rate="+0%")
        pace.record(87.0, base=self.base, voice=VOICE, rate="-8%")
        wpm, source, rows = pace.resolve(dict(CFG), base=self.base)
        self.assertEqual((wpm, source), (87.0, "median"))
        self.assertEqual(len(rows), 1)


if __name__ == "__main__":
    unittest.main()
