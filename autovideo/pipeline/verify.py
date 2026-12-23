"""التحقق من الفيديو النهائي نفسه: المدة، الصوت، الترجمة المحروقة، والعلامة.

الاختبارات بتتأكد إن الكود بيشتغل، لكن مش بتشوف الفيديو اللي طلع فعلاً: الترجمة
مثلاً اتبرمجت شهور من غير ما تترسم لأن البارامتر كان ميت. عشان كده كل فحص هنا
بيقرا من work/final.mp4 بالبكسل والصوت، وبيطبع القيمة اللي قاسها، وبيرمي
PermanentError لو الشرط مش متحقق عشان البناء يوقف بدل ما ينشر فيديو ناقص.
"""
import os
import re
import subprocess

from autovideo import config
from autovideo.errors import PermanentError

BAND = 0.22        # آخر 22% من الصورة: شريط الترجمة
CORNER_W = 0.28    # عرض ركن العلامة المائية (يمين تحت)
CORNER_H = 0.084
TRANS_MIN = 4.0    # متوسط الانتقالات في الصف عشان يعتبر نص
CAPTION_SHARE = 0.7
WM_SHARE = 0.75


def _gray(path, t, crop_w, crop_h):
    """إطار واحد رمادي (crop من يمين تحت أو الشريط السفلي) كـ bytes."""
    x, y = ("iw-%d" % crop_w), ("ih-%d" % crop_h)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-ss", "%.3f" % t, "-i", path,
           "-frames:v", "1", "-vf",
           "crop=%d:%d:%s:%s,format=gray" % (crop_w, crop_h, x, y),
           "-f", "rawvideo", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
    except Exception:
        return b""
    if len(r.stdout) != crop_w * crop_h:
        return b""
    return r.stdout


def _text_stats(buf, w, h, thr=200):
    """(نسبة البكسل الفاتح، الانتقالات لكل صف، عدد صفوف النص).

    النص المحروق أبيض بحدود سودا، فالصف اللي فيه حروف فيه انتقالات كتير
    بين فاتح وغامق. صورة فاتحة سادة أو خلفية مليانة تفاصيل بتطلع انتقالات
    قليلة، وده اللي بيفرّق الترجمة عن مجرد خلفية فاتحة.
    """
    if not buf:
        return 0.0, 0.0, 0
    rows = [buf[y * w:(y + 1) * w] for y in range(h)]
    bright = sum(1 for p in buf if p >= thr) / float(len(buf))
    trans = 0
    text_rows = 0
    for row in rows:
        c = 0
        prev = row[0] >= thr
        for p in row[1:]:
            cur = p >= thr
            if cur != prev:
                c += 1
            prev = cur
        trans += c
        if c >= 6:
            text_rows += 1
    return bright, trans / float(h), text_rows


def _vtt_cues(path):
    """أوقات البداية والنهاية من ملف vtt (ثواني)."""
    try:
        with open(path, encoding="utf-8") as f:
            txt = f.read()
    except OSError:
        return []
    cues = []
    for m in re.finditer(r"(\d+):(\d+):([\d.]+)\s*-->\s*(\d+):(\d+):([\d.]+)", txt):
        g = [float(x) for x in m.groups()]
        cues.append((g[0] * 3600 + g[1] * 60 + g[2], g[3] * 3600 + g[4] * 60 + g[5]))
    return cues


def cue_times(job, work, limit=12):
    """أوقات في التايم لاين النهائي يكون فيها تعليق، من ملفات vtt والمشاهد."""
    starts = job.get("scene_starts") or []
    n = len(job.get("scenes") or [])
    times = []
    for i in range(n):
        vtt = os.path.join(work, "%d.vtt" % i)
        if not os.path.exists(vtt):
            continue
        base = starts[i] if i < len(starts) else None
        if base is None:
            continue
        for s, e in _vtt_cues(vtt)[:3]:
            times.append(base + (s + e) / 2.0)
    if not times:
        return []
    step = max(1, len(times) // limit)
    return times[::step][:limit]


def _duration(path):
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path], timeout=120).decode().strip()
        return float(out)
    except Exception:
        return 0.0


def _volumes(path):
    """(mean, max) بالديسيبل من volumedetect."""
    try:
        r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", path,
                            "-af", "volumedetect", "-vn", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=1800)
    except Exception:
        return None, None
    err = r.stderr or ""
    mean = re.search(r"mean_volume:\s*(-?[\d.]+)", err)
    peak = re.search(r"max_volume:\s*(-?[\d.]+)", err)
    return (float(mean.group(1)) if mean else None,
            float(peak.group(1)) if peak else None)


def check_duration(path, job, cfg):
    """المدة مقابل الهدف (target_secs اللي بيتحسب من دقايق المهمة)."""
    d = _duration(path)
    try:
        target = float((job or {}).get("target_secs") or 0)
    except (TypeError, ValueError):
        target = 0.0
    if target <= 0:
        print("VERIFY duration: %.1fs (no target set) OK" % d, flush=True)
        return True
    ratio = d / target if target else 0.0
    ok = 0.90 <= ratio <= 1.30
    print("VERIFY duration: %.1fs vs target %.0fs (%+.1f%%) %s"
          % (d, target, (ratio - 1) * 100, "OK" if ok else "FAIL"), flush=True)
    return ok


def check_audio(path):
    """مسار الصوت موجود، مش ساكت، ومستواه في المدى."""
    mean, peak = _volumes(path)
    if mean is None or peak is None:
        print("VERIFY audio: could not measure volume FAIL", flush=True)
        return False
    ok = peak > -20.0 and -32.0 <= mean <= -6.0 and peak <= 0.5
    print("VERIFY audio: mean %.1f dB, peak %.1f dB %s"
          % (mean, peak, "OK" if ok else "FAIL"), flush=True)
    return ok


def check_captions(path, job, work, cfg):
    """الترجمة مرسومة فعلاً جوه الصورة، مش بس مكتوبة في الكود."""
    if not cfg.get("subs", True):
        print("VERIFY captions: disabled by config (subs=false) skipped", flush=True)
        return True
    times = cue_times(job or {}, work)
    if not times:
        print("VERIFY captions: no subtitle cues found in work/ FAIL", flush=True)
        return False
    w, h = 0, 0
    hits = 0
    ratios = []
    for t in times:
        if not w:
            w = int(cfg.get("_vw") or 1280)
            h = int(cfg.get("_vh") or 720)
        buf = _gray(path, t, w, int(h * BAND))
        bright, trans, rows = _text_stats(buf, w, int(h * BAND))
        need = max(6, int(int(h * BAND) * 0.08))
        if rows >= need and trans >= TRANS_MIN:
            hits += 1
            ratios.append(trans)
    share = hits / float(len(times))
    ok = share >= CAPTION_SHARE
    print("VERIFY captions: %d/%d cue frames show burned text (%.0f%%), "
          "edges/row %.1f %s"
          % (hits, len(times), share * 100,
             (sum(ratios) / len(ratios)) if ratios else 0.0,
             "OK" if ok else "FAIL"), flush=True)
    return ok


def check_watermark(path, job, cfg):
    """العلامة المائية في ركنها في أغلب الإطارات."""
    if not cfg.get("watermark", True):
        print("VERIFY watermark: disabled by config (watermark=false) skipped", flush=True)
        return True
    # صور Pollinations غير المقصوصة فيها لوجو بتاعهم في نفس الركن، فالفحص مش
    # قادر يفرّق بينه وبين علامتنا: بنقول كده بدل ما نعدّي على لوجو حد تاني.
    raw = [k + 1 for k, sc in enumerate((job or {}).get("scenes") or [])
           if sc.get("fallback_image") == "pollinations"]
    if raw:
        print("VERIFY watermark: scenes %s use an uncropped Pollinations image - "
              "its logo sits in the same corner, so this check cannot tell theirs "
              "from ours, skipped" % ",".join(str(x) for x in raw[:8]), flush=True)
        return True
    cropped = sum(1 for sc in (job or {}).get("scenes") or []
                  if sc.get("fallback_image") == "crop")
    if cropped:
        print("VERIFY watermark: %d scenes use cropped fallback images (clean)"
              % cropped, flush=True)
    try:
        d = _duration(path)
    except Exception:
        d = 0.0
    if d <= 0:
        print("VERIFY watermark: no duration FAIL", flush=True)
        return False
    w = int(cfg.get("_vw") or 1280)
    h = int(cfg.get("_vh") or 720)
    cw, ch = int(w * CORNER_W), max(20, int(h * CORNER_H))
    n = 8
    hits = 0
    for k in range(n):
        t = d * (0.1 + 0.8 * k / float(n - 1))
        buf = _gray(path, t, cw, ch)
        bright, trans, rows = _text_stats(buf, cw, ch, thr=170)
        if rows >= max(5, int(ch * 0.18)) and trans >= TRANS_MIN:
            hits += 1
    share = hits / float(n)
    ok = share >= WM_SHARE
    print("VERIFY watermark: %d/%d frames show it in the corner (%.0f%%) %s"
          % (hits, n, share * 100, "OK" if ok else "FAIL"), flush=True)
    return ok


def verify_final(path, job=None, work=None, cfg=None):
    """كل الفحوص على الفيديو النهائي. بيرمي PermanentError لو أي واحد فشل."""
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    # بوابة حجم بسيطة بس: الفحص الحقيقي هو المدة والمسارات والصوت بعدها،
    # والحد الكبير كان بيرفض فيديوهات سليمة قصيرة (اختبارات أو مشاهد قليلة).
    if not os.path.isfile(path) or os.path.getsize(path) < 20000:
        raise PermanentError("الفيديو النهائي مش موجود أو صغير: " + str(path))
    # أبعاد الفيديو الحقيقية، مش افتراض
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "csv=p=0", path],
            timeout=120).decode().strip()
        w, h = [int(x) for x in out.split(",")[:2]]
    except Exception:
        w, h = 0, 0
    if not (w and h):
        raise PermanentError("مقدرناش نقرا أبعاد الفيديو النهائي")
    cfg = dict(cfg)
    cfg["_vw"], cfg["_vh"] = w, h
    checks = [
        ("duration", check_duration(path, job, cfg)),
        ("audio", check_audio(path)),
        ("captions", check_captions(path, job, work, cfg)),
        ("watermark", check_watermark(path, job, cfg)),
    ]
    bad = [name for name, ok in checks if not ok]
    if bad:
        raise PermanentError("فيديو ناقص: " + "، ".join(bad)
                             + " (راجع سطور VERIFY فوق)")
    print("VERIFY: all checks passed (%dx%d)" % (w, h), flush=True)
    return True
