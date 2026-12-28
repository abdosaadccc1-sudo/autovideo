#!/usr/bin/env python3
"""الريبو بقى عام: مفيش سر متدفوع، ولا ملف لوج متدفوع.

الملفين دول كانوا متدفوعين فعلاً وبيتجددوا مع كل تشغيل، فالحذف لوحده مش كفاية:
الاختبار ده بيفشل لو رجعوا، أو لو ظهر أي توكن حقيقي في أي ملف متدفوع.
"""
import os
import re
import shutil
import subprocess
import unittest

import helpers  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ملفات ممنوعة تتدفع بأي شكل: توكنات متجدددة وملفات لوج (بتطبع توكنات).
FORBIDDEN = ("tiktok_token.json", "tiktok.json", "config.json",
             "new_secret.json", "adhkar_cron.log")

# أشكال التوكنات الحقيقية: فيسبوك، تيك توك، جوجل، OpenRouter.
SECRET_PATTERNS = (
    r"EAA[A-Za-z0-9]{30,}",           # Facebook page/user token
    r"GOCSPX-[A-Za-z0-9_-]{20,}",     # Google client secret
    r"ya29\.[A-Za-z0-9_-]{30,}",      # Google access token
    r"AIza[A-Za-z0-9_-]{30,}",        # Google API key
    r"sk-or-v1-[A-Za-z0-9]{20,}",     # OpenRouter key
)

# ملفات مسموح فيها الأشكال دي كقيم تجريبية: الاختبارات نفسها.
# bg/*.b64 = صور خلفيات الكروت متشفّرة base64 (مش أسرار). الماسح بيشوف
# في البايتات العشوائية "توكن" وهمي، فالمجلد مستثنى صريح.
ALLOWED = ("tests/", "docs/", "bg/")

# ملفات .b64 = صور متشفّرة base64 (خلفيات الكروت وغلاف الحلقة). البايتات
# العشوائية بتطابق أشكال التوكنات وهي مش أسرار، فالإمتداد ده مستثنى صريح.
ALLOWED_SUFFIX = (".b64",)


def _git(*args):
    return subprocess.run(("git",) + args, cwd=ROOT, capture_output=True,
                          text=True, timeout=60)


def _tracked():
    if not shutil.which("git"):
        raise unittest.SkipTest("git مش متاح")
    r = _git("ls-files")
    if r.returncode != 0:
        raise unittest.SkipTest("مش ريبو git: %s" % (r.stderr or "")[:100])
    return [line for line in r.stdout.splitlines() if line.strip()]


class NoSecretsInRepoTests(unittest.TestCase):
    def test_no_secret_file_is_tracked(self):
        tracked = set(_tracked())
        bad = [f for f in FORBIDDEN if f in tracked]
        self.assertEqual(bad, [], "ملفات سرية متدفوعة: " + ", ".join(bad))

    def test_no_tracked_file_holds_a_real_looking_token(self):
        hits = []
        for path in _tracked():
            if path.startswith(ALLOWED) or path.endswith(ALLOWED_SUFFIX):
                continue
            full = os.path.join(ROOT, path)
            try:
                if os.path.getsize(full) > 2_000_000:
                    continue
                with open(full, "rb") as f:
                    raw = f.read()
            except OSError:
                continue
            # الملفات الثنائية (خطوط، صور) مش نص: القراءة كـUTF-8 بتطلع
            # "توكنات" وهمية من بايتات عشوائية.
            if b"\x00" in raw:
                continue
            body = raw.decode("utf-8", errors="ignore")
            for pattern in SECRET_PATTERNS:
                if re.search(pattern, body):
                    hits.append(path)
                    break
        self.assertEqual(hits, [], "توكن حقيقي في ملف متدفوع: " + ", ".join(hits))


if __name__ == "__main__":
    unittest.main()
