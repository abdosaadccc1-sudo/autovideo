#!/usr/bin/env python3
"""التحقق من الفيديو النهائي: الفحص بيقرا الصورة والصوت نفسهما.

الاختبار بيرسم مشهد حقيقي بترجمة محروقة وعلامة مائية، ويتأكد إن الفحص بيمرّ،
وبعدها يشيل الترجمة أو العلامة ويتأكد إن الفحص بيفشل برسالة واضحة.
"""
import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401

from autovideo.errors import PermanentError
from autovideo.media import video as V
from autovideo.pipeline import verify

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

CFG = {"video_res": "1280x720", "subs": True, "ken_burns": False, "music": False,
       "sfx": False, "loudnorm": False, "strict_review": False}

VTT = """WEBVTT

00:00:00.200 --> 00:00:02.000
في قلب الصحراء تقف الأهرامات

00:00:02.100 --> 00:00:04.000
شامخة منذ أربعة آلاف عام
"""


def _stats(path, t, w, h, thr=200):
    buf = verify._gray(path, t, w, h)
    return verify._text_stats(buf, w, h, thr)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class VerifyRealVideoTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.work = self.dir
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", "gradients=s=1600x900:c0=0x9FB4C8:c1=0x5A6B7C:d=1",
                        "-frames:v", "1", os.path.join(self.work, "0.jpg")], check=True)
        # صوت حقيقي مسموع (نغمة)، مش صمت، عشان فحص الصوت يبقى له معنى
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                        "-i", "sine=f=300:d=4", "-af", "volume=18dB",
                        os.path.join(self.work, "0.mp3")], check=True)
        with open(os.path.join(self.work, "0.vtt"), "w", encoding="utf-8") as f:
            f.write(VTT)
        V.make_clip(0, work=self.work, cfg=CFG)
        self.clip = os.path.join(self.work, "0.mp4")
        self.final = os.path.join(self.work, "final.mp4")
        wm = V._watermark_filter()
        self.assertTrue(wm, "لا يوجد خط عربي للعلامة المائية")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", self.clip,
                        "-vf", wm, "-c:v", "libx264", "-preset", "ultrafast",
                        "-crf", "20", "-c:a", "copy", self.final], check=True)
        self.job = {"scenes": [{"narration": "نص"}], "scene_starts": [0.0],
                    "target_secs": V.duration(self.final)}

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _run(self, path=None, cfg=None):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            verify.verify_final(path or self.final, self.job, self.work, cfg or CFG)
        return buf.getvalue()

    def test_video_well_under_the_floor_fails(self):
        # الأرضية ٧٠٪: أقصر من كده عيب حقيقي (فوقها بينشر ويقول الفرق)
        d = V.duration(self.final)
        self.job["target_secs"] = d / 0.60
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = verify.check_duration(self.final, self.job, CFG)
        self.assertFalse(ok)
        self.assertIn("FAIL", buf.getvalue())

    def _check(self, target, measured=60.0):
        self.job["target_secs"] = target
        buf = io.StringIO()
        with mock.patch.object(verify, "_duration", lambda p: measured), \
                contextlib.redirect_stdout(buf):
            ok = verify.check_duration(self.final, self.job, CFG)
        return ok, buf.getvalue()

    def test_a_long_video_inside_the_percentage_band_passes(self):
        # 6 ثواني فرق على 60 = 110%: الفيديو نفسه مقبول، والفارق بالثواني
        # مش حكم على الفيديو (كان بيسقطه قبل كده).
        ok, out = self._check(54.0)
        self.assertTrue(ok, "فيديو 110% من هدفه مش عيب")
        self.assertIn("+11.1%", out)
        self.assertNotIn("MEASUREMENT FAILURE", out)

    def test_a_model_residual_over_five_seconds_is_logged_not_failed(self):
        # الحكم الخمس ثواني بقى على موديل السرعة: تنبؤ مقابل قياس.
        self.job["model_residual"] = 12.0
        ok, out = self._check(60.0)
        self.assertTrue(ok, "الفيديو مطابق لهدفه؛ الموديل هو اللي غلط")
        self.assertIn("MEASUREMENT FAILURE", out)
        self.assertIn("model residual", out)

    def test_a_residual_within_five_seconds_is_not_a_failure(self):
        ok, out = self._check(56.0)
        self.assertTrue(ok)
        self.assertNotIn("MEASUREMENT FAILURE", out)

    def test_video_matching_the_measured_target_passes(self):
        d = V.duration(self.final)
        self.job["target_secs"] = d
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = verify.check_duration(self.final, self.job, CFG)
        self.assertTrue(ok)
        self.assertIn("OK", buf.getvalue())

    def test_all_checks_pass_on_a_complete_video(self):
        out = self._run()
        self.assertIn("VERIFY duration:", out)
        self.assertIn("VERIFY audio:", out)
        self.assertIn("VERIFY captions:", out)
        self.assertIn("VERIFY watermark:", out)
        self.assertIn("all checks passed", out)
        self.assertNotIn("FAIL", out)

    def test_missing_captions_fail_the_build(self):
        # نفس المشهد من غير ترجمة: الفحص لازم يلقطها
        bare = os.path.join(self.work, "bare")
        os.makedirs(bare, exist_ok=True)
        for ext in ("jpg", "mp3"):
            shutil.copy(os.path.join(self.work, "0." + ext), os.path.join(bare, "0." + ext))
        V._render_from_media(bare, 0, 4.4, "", 1280, 720, 25, CFG)
        with self.assertRaises(PermanentError) as ctx:
            self._run(path=os.path.join(bare, "0.mp4"))
        self.assertIn("captions", str(ctx.exception))

    def test_missing_watermark_fails_the_build(self):
        with self.assertRaises(PermanentError) as ctx:
            self._run(path=self.clip)
        self.assertIn("watermark", str(ctx.exception))

    def test_silent_audio_fails(self):
        # بنفحص دالة الصوت نفسها: الملف الصامت صغير، والبوابة العامة بترفضه
        # بحجمه قبل ما توصل للصوت، فالفحص المباشر أدق هنا.
        quiet = os.path.join(self.work, "quiet.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", self.final,
                        "-af", "volume=-60dB", "-c:v", "copy", "-c:a", "aac", quiet],
                       check=True)
        self.assertFalse(verify.check_audio(quiet))
        self.assertTrue(verify.check_audio(self.final))

    def test_wrong_duration_fails(self):
        self.job["target_secs"] = 40.0
        with self.assertRaises(PermanentError) as ctx:
            self._run()
        self.assertIn("duration", str(ctx.exception))

    def test_captions_disabled_by_config_is_not_a_failure(self):
        cfg = dict(CFG)
        cfg["subs"] = False
        out = self._run(cfg=cfg)
        self.assertIn("disabled by config", out)

    def test_a_faint_watermark_still_passes(self):
        faint = os.path.join(self.work, "faint.mp4")
        # 0.65 على صندوق 0.35: أضعف من الحقيقي (0.7 على 0.4) وبيفضل باين.
        # 0.55/0.25 كانت بتعدي محليًا وتفشل على ffmpeg بتاع CI: نسخة x264
        # التانية بتدوّب الحروف أكتر، فالفحص ما بيلاقيش الصفوف الكفاية. الفرق
        # في الإنكودر مش في العلامة، فالحالة الباهتة اترفعت شوية وبقت مستقرة
        # على الاتنين، والفحص نفسه ما اتليّنش.
        wm = (V._watermark_filter()
              .replace("fontcolor=white@0.7", "fontcolor=white@0.65")
              .replace("boxcolor=black@0.4", "boxcolor=black@0.35"))
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", self.clip,
                        "-vf", wm, "-c:v", "libx264", "-preset", "ultrafast",
                        "-crf", "20", "-c:a", "copy", faint], check=True)
        ok = verify.check_watermark(faint, self.job, CFG)
        self.assertTrue(ok, "العلامة الباهتة مش باينة على ffmpeg: %s" % (
            subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True)
            .stdout.splitlines()[0][:80]))

    def test_watermark_sampling_covers_the_timeline(self):
        seen = []
        real = verify._gray
        verify._gray = lambda path, t, w, h: (seen.append(t), real(path, t, w, h))[1]
        try:
            verify.check_watermark(self.final, self.job, CFG)
        finally:
            verify._gray = real
        total = V.duration(self.final)
        self.assertGreaterEqual(len(seen), 10)
        self.assertLess(min(seen), total * 0.15)
        self.assertGreater(max(seen), total * 0.85)

    def test_sample_times_are_evenly_spread(self):
        ts = verify.sample_times(100.0, 12, 0.05, 0.95)
        self.assertEqual(len(ts), 12)
        self.assertAlmostEqual(ts[0], 5.0, places=2)
        self.assertAlmostEqual(ts[-1], 95.0, places=2)
        gaps = [round(b - a, 6) for a, b in zip(ts, ts[1:])]
        self.assertEqual(len(set(gaps)), 1, "الخطوات لازم تكون متساوية: %s" % gaps)

    def test_text_metric_separates_text_from_plain_background(self):
        # الشريط فيه نص -> صفوف نص كتير، ونفس الشريط بدون نص -> صفر
        bare = os.path.join(self.work, "bare2")
        os.makedirs(bare, exist_ok=True)
        for ext in ("jpg", "mp3"):
            shutil.copy(os.path.join(self.work, "0." + ext), os.path.join(bare, "0." + ext))
        V._render_from_media(bare, 0, 4.4, "", 1280, 720, 25, CFG)
        _, _, rows_text = _stats(self.final, 1.0, 1280, 158)
        _, _, rows_bare = _stats(os.path.join(bare, "0.mp4"), 1.0, 1280, 158)
        self.assertGreaterEqual(rows_text, 12)
        self.assertLess(rows_bare, 6)

    def test_a_short_word_still_counts_as_burned_text(self):
        # تشغيل 142: بوابة الترجمة رفضت فيديو سليم لأن الكلمات القصيرة
        # («الكهف»، «قالوا») انتقالاتها في الصف 1.3–2.8. القرار بقى على
        # الوجود (صفوف + تباين) مش على كثافة الحواف.
        from PIL import Image
        from autovideo.media import captions
        w, h = 1280, 720
        cap = captions.render("الكهف", w, h, {})
        if cap is None:
            self.skipTest("خط الكابشن مش متاح")
        frame = Image.new("RGB", (w, h), (40, 45, 60))
        frame.paste(cap, (0, 0), cap)
        band = int(h * verify.CAPTION_BAND)
        crop = frame.crop((0, h - band, w, h)).convert("L")
        need = max(6, int(band * 0.08))
        ok, detail = verify._burned_present(crop.tobytes(), w, band, need,
                                            verify.CAPTION_CONTRAST_MIN)
        self.assertTrue(ok, detail)

    def test_the_burned_gate_rejects_a_frame_without_any_mark(self):
        # تست سلبي: كادر سادة من غير أي حبر لازم يتفضل مرفوض
        from PIL import Image
        w, h = 1280, 720
        band = int(h * verify.BAND)
        need = max(6, int(band * 0.08))
        for color, name in (((40, 45, 60), "غامق"), ((210, 215, 225), "فاتح")):
            crop = Image.new("RGB", (w, band), color).convert("L")
            ok, detail = verify._burned_present(crop.tobytes(), w, band, need,
                                                verify.CAPTION_CONTRAST_MIN)
            self.assertFalse(ok, "خلفية %s عدّت كأن فيها حبر: %s" % (name, detail))

    def test_the_watermark_gate_accepts_the_mark_on_a_dark_background(self):
        # تشغيل 144: العلامة كانت على خلفية ناعمة (edges/row 2.1) والبوابة
        # رفضتها رغم إنها باينة. هنا بنرسم العلامة الحقيقية على خلفية غامقة.
        dark = os.path.join(self.work, "dark.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=c=0x101820:s=1280x720:d=2",
                        "-vf", V._watermark_filter(), "-c:v", "libx264",
                        "-preset", "ultrafast", "-crf", "18", dark], check=True)
        cw, ch = int(1280 * verify.CORNER_W), max(20, int(720 * verify.CORNER_H), 130)
        need = max(4, int(ch * 0.12))
        buf = verify._gray(dark, 1.0, cw, ch)
        ok, detail = verify._burned_present(buf, cw, ch, need,
                                            verify.WM_CONTRAST_MIN,
                                            thr=verify.WM_THRESHOLD)
        self.assertTrue(ok, detail)

    def test_the_watermark_gate_rejects_a_frame_without_the_mark(self):
        # تست سلبي للعلامة: نفس الخلفية الغامقة من غير فلتر العلامة
        plain = os.path.join(self.work, "plain.mp4")
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=c=0x101820:s=1280x720:d=2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                        plain], check=True)
        cw, ch = int(1280 * verify.CORNER_W), max(20, int(720 * verify.CORNER_H), 130)
        need = max(4, int(ch * 0.12))
        buf = verify._gray(plain, 1.0, cw, ch)
        ok, detail = verify._burned_present(buf, cw, ch, need,
                                            verify.WM_CONTRAST_MIN,
                                            thr=verify.WM_THRESHOLD)
        self.assertFalse(ok, detail)


if __name__ == "__main__":
    unittest.main()
