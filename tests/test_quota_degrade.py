#!/usr/bin/env python3
"""الكوتة خلصت (429): البناء بيكمل بالسكربت اللي معاه بدل ما يضيع التشغيل.

الاستثناء الوحيد إن السكربت يبقى قصير لدرجة إن الفيديو يطلع ناقص بشكل واضح،
ساعتها البناء بيقف برسالة صريحة. وأي خطأ تاني سلوكه زي ما كان.
"""
import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.errors import PermanentError, QuotaStop
from autovideo.pipeline import length
from autovideo.script import factcheck, writer

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

# سرعة صوت مثبتة: الاختبارات دي بتقيس سياسة الكوتة والحد الأدنى، مش موديل
# المدة. الموديل الحقيقي بيتعلم من pace_history.json وبيتغيّر مع كل تركيب
# (آخر تركيب: 0.01328 ثانية للحرف و0.451 للكلمة)، فمن غير تثبيت السرعة
# الأرقام المتوقعة هنا بتتحرك مع كل تشغيل حقيقي. 100 كلمة/دقيقة = 300 كلمة
# لثلاث دقايق، والهدف 316 بعد هامش التدقيق.
FIXED = {"voice_wpm": 100}


def script(words_each=5, n=2):
    return {"topic": "موضوع (Topic)", "title": "عنوان", "description": "وصف",
            "scenes": [{"narration": " ".join(["كلمة"] * words_each),
                        "image_prompt": "x", "search_query": "x"} for _ in range(n)]}


def data():
    return {"topic": "الأهرامات (Egyptian pyramids)", "title": "عنوان",
            "description": "وصف",
            "scenes": [{"narration": "مشهد أول عن الأهرامات"},
                       {"narration": "مشهد تاني عن الأهرامات"}]}


def quota_boom(prompt):
    raise QuotaStop("Gemini quota exhausted (429)")


class ExpansionQuotaTests(unittest.TestCase):
    """٣ دقايق = 297 كلمة بالموديل، والهدف بالهامش 313، والحد الأدنى 80% = 238."""

    def test_quota_in_expansion_continues_with_the_short_script(self):
        calls, logs = [], []

        def gem(p):
            calls.append(p)
            raise QuotaStop("Gemini quota exhausted (429)")

        d = script(words_each=130, n=2)          # 260 كلمة: فوق الحد، تحت الهدف
        out = writer.enforce_length(d, 3, 2, 130, gemini_fn=gem, cfg=dict(FIXED), log=logs.append)
        self.assertIs(out, d)
        self.assertEqual(len(calls), 1)          # محاولة واحدة على الكوتة، مفيش إعادة
        self.assertEqual(writer.count_words(d), 260)
        self.assertIn("QUOTA: expansion skipped, continuing with 260 words (target 316)",
                      logs)
        self.assertTrue(any(m.startswith("QUOTA: continuing with the short script")
                            for m in logs), logs)

    def test_quota_below_the_floor_continues_and_says_so(self):
        # قرار صاحب المشروع: السكربت القصير بيكمّل، وأرضية المدة هي اللي بتحكم
        d = script(words_each=80, n=2)           # 160 كلمة من 300 = 53%
        logs = []
        out = writer.enforce_length(d, 3, 2, 80, gemini_fn=quota_boom,
                                    cfg=dict(FIXED), log=logs.append)
        self.assertIs(out, d)
        self.assertTrue(any("continuing" in m or "بيكمّل" in m for m in logs), logs)

    def test_floor_is_the_existing_min_fill_knob(self):
        d = script(words_each=80, n=2)           # 160 من 300، والحد هنا 50%
        out = writer.enforce_length(d, 3, 2, 80, gemini_fn=quota_boom,
                                    cfg=dict(FIXED, fact_check_min_fill=0.5),
                                    log=lambda m: None)
        self.assertIs(out, d)

    def test_permanent_error_still_stops_the_build(self):
        def boom(p):
            raise PermanentError("مفتاح Gemini غلط")
        with self.assertRaises(PermanentError):
            writer.enforce_length(script(words_each=130, n=2), 3, 2, 130,
                                  gemini_fn=boom, cfg=dict(FIXED), log=lambda m: None)

    def test_generic_error_keeps_its_retry(self):
        calls = []

        def flaky(p):
            calls.append(p)
            raise RuntimeError("network")
        out = writer.enforce_length(script(words_each=130, n=2), 3, 2, 130,
                                    gemini_fn=flaky, cfg=dict(FIXED), log=lambda m: None)
        self.assertIsNotNone(out)
        self.assertEqual(len(calls), 4)          # محاولة + إعادة في كل محاولة فرض طول، زي ما كان


class ProofreadQuotaTests(unittest.TestCase):
    def test_quota_in_proofread_keeps_the_text(self):
        d = data()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = writer.proofread(d, gemini_fn=quota_boom, cfg={"proofread": True})
        self.assertIn("QUOTA: proofread skipped", buf.getvalue())
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")


class FactCheckQuotaTests(unittest.TestCase):
    def test_quota_in_fact_check_keeps_the_unchecked_text(self):
        calls = []

        def boom(p):
            calls.append(1)
            raise QuotaStop("Gemini quota exhausted (429)")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = factcheck.fact_check_v1(data(), boom, cfg=dict(FIXED))
        log = buf.getvalue()
        self.assertEqual(len(calls), 1)          # مفيش إعادة على الكوتة
        self.assertIn("QUOTA: fact_check skipped", log)
        self.assertIn("FACTCHECK SKIPPED", log)
        self.assertIn("quota exhausted", log)
        self.assertIn("fact_check_skipped", out)
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")

    def test_quota_in_fact_check2_keeps_the_text(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            out = factcheck.fact_check2(data(), quota_boom,
                                        cfg={"fact_check2": True, "wiki_check": False})
        self.assertIn("QUOTA: fact_check2 skipped", buf.getvalue())
        self.assertEqual(out["scenes"][0]["narration"], "مشهد أول عن الأهرامات")

    def test_permanent_error_in_fact_check_still_stops_the_build(self):
        def boom(p):
            raise PermanentError("مفتاح Gemini غلط")
        with self.assertRaises(PermanentError):
            factcheck.fact_check_v1(data(), boom, cfg=dict(FIXED))


class _Resp(object):
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload or {}
        self.text = "quota" if status == 429 else "x"

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP %s" % self.status_code)


class _HTTP(object):
    """بديل requests: بيرد بالردود بالترتيب ويسجّل عناوين النداءات."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kw):
        self.calls.append(url)
        return self.responses.pop(0)


def _ok(payload):
    import json
    text = json.dumps(payload, ensure_ascii=False)
    return _Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}}]})


def _model(url):
    return url.split("/models/")[1].split(":")[0]


CFG2 = {"gemini_key": "k", "gemini_model": "m1", "gemini_fallbacks": ["m2"],
        "voice_wpm": 100}


class RotationTests(unittest.TestCase):
    """429 على الموديل الأول مش نهاية التشغيل: بندور على اللي بعده الأول."""

    def test_quota_on_the_primary_rotates_and_the_script_stays_full_length(self):
        full = {"scenes": [{"i": i, "narration": " ".join(["كلمة"] * 160)}
                           for i in range(2)]}
        http = _HTTP(_Resp(429), _ok(full))
        logs, out_buf = [], io.StringIO()
        d = script(words_each=130, n=2)          # 260 كلمة، والمدة محتاجة 300
        with contextlib.redirect_stdout(out_buf):
            out = writer.enforce_length(
                d, 3, 2, 130, cfg=CFG2, log=logs.append,
                gemini_fn=lambda p: writer.gemini(p, CFG2, http, lambda s: None))
        self.assertEqual(writer.count_words(out), 320)   # اتطوّل بدل ما ينقص
        self.assertEqual([_model(u) for u in http.calls], ["m1", "m2"])
        self.assertIn("out of quota", out_buf.getvalue())
        self.assertIn("answered from model m2", out_buf.getvalue())
        self.assertFalse(any(m.startswith("QUOTA: expansion skipped") for m in logs), logs)

    def test_quota_on_every_model_degrades_with_the_warning(self):
        http = _HTTP(_Resp(429), _Resp(429))
        logs = []
        d = script(words_each=130, n=2)
        with contextlib.redirect_stdout(io.StringIO()):
            out = writer.enforce_length(
                d, 3, 2, 130, cfg=CFG2, log=logs.append,
                gemini_fn=lambda p: writer.gemini(p, CFG2, http, lambda s: None))
        self.assertEqual(len(http.calls), 2)     # محاولة واحدة لكل موديل
        self.assertIs(out, d)
        self.assertEqual(writer.count_words(out), 260)
        self.assertIn("QUOTA: expansion skipped, continuing with 260 words (target 316)",
                      logs)

    def test_a_non_quota_error_still_fails_the_build(self):
        http = _HTTP(_Resp(403))
        with self.assertRaises(PermanentError):
            writer.enforce_length(
                script(words_each=130, n=2), 3, 2, 130, cfg=CFG2, log=lambda m: None,
                gemini_fn=lambda p: writer.gemini(p, CFG2, http, lambda s: None))
        self.assertEqual(len(http.calls), 1)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class LengthStageQuotaTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.mkdtemp()
        self.texts = ["مشهد قصير عن الأهرامات", "مشهد عن النيل"]
        self.job = {"scenes": [{"narration": t, "tts": t, "audio": True, "clip": True}
                               for t in self.texts]}
        for i in range(2):
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                            "-t", "3.0", os.path.join(self.work, "%d.mp3" % i)],
                           check=True)
            open(os.path.join(self.work, "%d.vtt" % i), "w").close()
            open(os.path.join(self.work, "%d.mp4" % i), "w").close()

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_quota_after_audio_keeps_the_video(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            grew = length.expand(self.job, self.work, 20.0, {}, quota_boom)
        self.assertFalse(grew)
        self.assertIn("QUOTA: length expansion skipped", buf.getvalue())
        self.assertTrue(os.path.exists(os.path.join(self.work, "0.mp3")))
        self.assertEqual(self.job["scenes"][0]["narration"], self.texts[0])


if __name__ == "__main__":
    unittest.main()
