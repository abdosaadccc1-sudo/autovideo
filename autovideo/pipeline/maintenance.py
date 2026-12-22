"""الصيانة: صحة الجهاز، وتنظيف ملفات العمل المؤقتة.

قاعدة التنظيف ثابتة: بنمسح الأسماء المعروفة بس، وبنحافظ على final.mp4
وعلى مجلدات القرآن وأي ملف مش معروف.
"""
import os
import re
import shutil
import subprocess

import requests

from autovideo import config
from autovideo.errors import PermanentError

EXACT_TEMP_FILES = {
    "list.txt",
    "intro_n.mp4",
    "final_m.mp4",
    "final_tt.mp4",
    "thumb_bg.jpg",
    "thumb_frame.jpg",
    "thumb.jpg",
}

TEMP_PATTERNS = (
    re.compile(r"^[0-9]+[.](?:jpg|mp3|mp4|txt)$"),
    re.compile(r"^[0-9]+_src[.]mp4$"),
    re.compile(r"^[0-9]+_[b-h][.]jpg$"),
    re.compile(r"^[A-Za-z0-9_-]+_n[.]mp4$"),
)


def is_known_temp(name):
    return name in EXACT_TEMP_FILES or any(p.fullmatch(name) for p in TEMP_PATTERNS)


def wipe_work(work=None):
    """يحذف ملفات العمل المؤقتة المعروفة فقط. بيرجع عدد اللي اتمسح."""
    work = work or config.WORK
    os.makedirs(work, exist_ok=True)
    removed = 0
    for entry in os.scandir(work):
        name = entry.name
        # لا ندخل أي مجلدات، خصوصًا Quran، ولا نحذف final.mp4.
        if entry.is_dir(follow_symlinks=False):
            continue
        if name == "final.mp4":
            continue
        if not is_known_temp(name):
            continue
        try:
            os.unlink(entry.path)
            removed += 1
        except OSError as e:
            raise PermanentError("تعذر حذف الملف المؤقت %s: %s" % (name, e))
    print("Work cleanup: removed", removed,
          "known temporary files; preserved Quran, final.mp4 and unknown files.")
    return removed


def health_check(cfg=None, base=None, http=requests, need_network=True):
    """يتأكد إن المفاتيح والأدوات والمساحة والنت جاهزين قبل أي شغل."""
    cfg = config.CFG if cfg is None else cfg
    base = base or config.BASE
    problems = []
    for k in ("gemini_key", "yt_client_id", "yt_client_secret", "yt_refresh_token"):
        if not cfg.get(k):
            problems.append("config.json missing: " + k)
    for tool in ("ffmpeg", "ffprobe"):
        try:
            subprocess.run([tool, "-version"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=20, check=True)
        except Exception:
            problems.append(tool + " not working")
    if cfg.get("tts_engine") == "edge" and not shutil.which("edge-tts"):
        problems.append("edge-tts not found")
    free_gb = shutil.disk_usage(base).free / 1e9
    need = cfg.get("min_free_gb", 1.0)
    if free_gb < need:
        problems.append("low disk space: %.2f GB free (need %.1f)" % (free_gb, need))
    if problems:
        raise PermanentError("health check: " + "; ".join(problems))
    if need_network:
        for name, url in (("Gemini", "https://generativelanguage.googleapis.com/"),
                          ("YouTube", "https://oauth2.googleapis.com/")):
            try:
                http.get(url, timeout=20)
            except requests.RequestException as e:
                raise requests.ConnectionError(
                    "health check: %s unreachable (%s)" % (name, type(e).__name__))
    print("Health check OK (disk %.1f GB free)" % free_gb)
