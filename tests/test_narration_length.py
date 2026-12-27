"""اختبار انحدار: صوت التعليق لازم يبقى بنفس طول الفيديو.

كل جزء بيتعمل بصوت أقصر من الفيديو بـ0.4 ثانية (make_clip بيضيف صمت في الآخر)،
وسلسلة acrossfade في concat_parts كانت بتاخد طول الصوت الحقيقي، فالتعليق كان
بيطلع أقصر من الفيديو بـ0.4 × عدد الأجزاء، وفحص silent_scenes كان بيلاقي ذيل
الفيديو ساكت. الاختبار ده بيبني أجزاء صناعية (نغمة + صورة) من غير أي مفاتيح
أو TTS، وبيتأكد إن الفرق بين الفيديو والتعليق صفر.
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from autovideo.media import video


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg مش متاح — اختبارات الفيديو بتتخطى")
class NarrationLengthTest(unittest.TestCase):
    def _part(self, path, video_len=2.4, audio_len=2.0):
        subprocess.run(
            ["ffmpeg", "-nostdin", "-y", "-loglevel", "error",
             "-f", "lavfi", "-i", "sine=frequency=300:duration=%s" % audio_len,
             "-f", "lavfi", "-i", "color=c=black:s=320x180:d=%s" % video_len,
             "-t", str(video_len), "-map", "1:v:0", "-map", "0:a:0",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-ar", "44100", "-ac", "2", path],
            check=True)

    def test_narration_is_as_long_as_the_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = os.path.join(tmp, "work")
            os.makedirs(work)
            for i in range(3):
                self._part(os.path.join(work, "%d.mp4" % i))
            cfg = {"music": False, "sfx": False, "loudnorm": False,
                   "watermark": False, "gen_intro": False, "gen_outro": False}
            job = {"scenes": [{}, {}, {}]}
            with mock.patch.object(video.config, "BASE", tmp), \
                    mock.patch.object(video.config, "WORK", work), \
                    mock.patch.object(video, "make_title_clip",
                                      return_value=None), \
                    mock.patch.object(video, "make_intro_outro_from_images",
                                      return_value=None):
                video.concat_parts(job, work, cfg)
            final = video.duration(os.path.join(work, "final.mp4"))
            narr = video.duration(os.path.join(work, "narration.m4a"))
            self.assertLessEqual(
                abs(final - narr), 0.15,
                "التعليق %.2fs والفيديو %.2fs - الفرق %.2fs"
                % (narr, final, final - narr))


if __name__ == "__main__":
    unittest.main()
