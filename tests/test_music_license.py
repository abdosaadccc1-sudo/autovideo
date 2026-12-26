#!/usr/bin/env python3
"""music.mp3 لازم يكون مسجّل في سجل التراخيص، وبالبصمة الصح.

الملف بيتحط في جذر المشروع وبيتكرر على كل فيديو، فلو اتغيّر من غير ما
يتسجل ترخيصه مفيش حاجة تانية هتلاحظ. التست ده بيفشل في الحالتين:
الملف مش مسجّل خالص، أو مسجّل ببصمة قديمة بعد ما الملف اتغيّر.
"""
import hashlib
import json
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUSIC = ROOT / "music.mp3"
RECORDS = ROOT / "media_licenses" / "records"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def music_assets():
    """كل أصل في السجلات بيشاور على music.mp3."""
    found = []
    for path in sorted(RECORDS.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        meta = data.get("metadata") or {}
        for asset in data.get("assets") or []:
            local = asset.get("local_file") or asset.get("asset_path") \
                or meta.get("asset_path") or ""
            if os.path.basename(str(local)) == "music.mp3":
                found.append((path.name, asset))
    return found


class MusicLicenseTests(unittest.TestCase):
    def test_music_file_exists(self):
        self.assertTrue(MUSIC.exists(), "music.mp3 مش موجود في جذر المشروع")

    def test_music_is_registered(self):
        self.assertTrue(
            music_assets(),
            "music.mp3 مش مسجّل في media_licenses/records — سجّل مصدره وترخيصه")

    def test_fingerprint_matches_a_record(self):
        current = sha256(MUSIC)
        matches = [a for _, a in music_assets() if a.get("sha256") == current]
        self.assertTrue(
            matches,
            "بصمة music.mp3 الحالية (%s) مش مطابقة لأي سجل — لو غيّرت الملف "
            "لازم تسجّل البصمة الجديدة في media_licenses/records" % current)

    def test_license_is_verified_or_explained(self):
        """الترخيص يا إما متحقق منه، يا إما مكتوب بالحرف ليه لسه مش متحقق.

        الحالة التانية مسموحة مؤقتًا (زي تراك قديم مجهول المصدر مستني
        الاستبدال)، بس لازم تتكتب: ملف مجهول من غير سبب مكتوب بيفشل.
        """
        for name, asset in music_assets():
            status = asset.get("license_status")
            self.assertIn(status, ("verified", "review_required", "unknown"),
                          "حالة ترخيص غريبة في %s" % name)
            self.assertTrue(asset.get("provider"), "مفيش مزوّد في %s" % name)
            if status == "verified":
                self.assertTrue(asset.get("license_url"),
                                "مفيش رابط ترخيص في %s" % name)
                self.assertTrue(asset.get("source_url"),
                                "مفيش رابط مصدر في %s" % name)
            else:
                self.assertTrue(
                    (asset.get("unresolved_reason") or "").strip(),
                    "الترخيص في %s مش متحقق ومفيش سبب مكتوب (unresolved_reason)" % name)


if __name__ == "__main__":
    unittest.main()
