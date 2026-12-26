"""الموسيقى الخلفية: التراك المرخّص بيتنزّل وقت البناء بدل ما يبقى blob في الريبو.

الملف اللي كان في الريبو (music.mp3) مصدره مش معروف، وده اللي وقّف نشر فيديو
على تيك توك. التراك البديل مسجّل في media_licenses/records بترخيص Pixabay
وبصمة sha256، والتنزيل بيتحقق من نفس البصمة قبل ما يستخدمه.
"""
import hashlib
import os
import shutil
import urllib.request

from autovideo import config

# الرابط المباشر للملف (رابط التحميل اللي فيه ?filename بيرجع 403 من غير referer)
URL = "https://cdn.pixabay.com/audio/2026/01/01/audio_5cc1a094c1.mp3"
SHA256 = "8d69d0ff13436d570cb0c4a4858f6d5bd3c8ba43423aa47dce59118585c24e1c"
NAME = "music_licensed.mp3"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure(work=None, log=print):
    """مسار التراك المرخّص، أو None لو التنزيل/التحقق فشل."""
    work = work or config.WORK
    dest = os.path.join(work, NAME)
    try:
        if os.path.exists(dest) and sha256(dest) == SHA256:
            return dest
        os.makedirs(work, exist_ok=True)
        part = dest + ".part"
        # الـCDN بيرفض الـUser-Agent الافتراضي بتاع urllib (403)
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=90) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
        got = sha256(part)
        if got != SHA256:
            os.remove(part)
            log("MUSIC: sha256 mismatch (got %s, want %s) - not using it"
                % (got[:12], SHA256[:12]))
            return None
        os.replace(part, dest)
        log("MUSIC: licensed track ready (%s)" % NAME)
        return dest
    except Exception as e:
        log("MUSIC: download failed (%r) - falling back to music.mp3" % e)
        return None
