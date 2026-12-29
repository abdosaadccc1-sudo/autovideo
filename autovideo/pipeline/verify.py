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
from autovideo.media import scene_variety

BAND = 0.22        # آخر 22% من الصورة: شريط الترجمة
# الكابشن بيترسم متمركز عند 0.76 من الارتفاع (media/captions.py)، فآخر 22%
# بيقطّع نصّه العلوي ويقيس الجزء السفلي بس: تشغيل 52379610964 وقع وrows=29
# مقابل 33 مطلوبة والكابشن محروق فعلًا. الشريط الأوسع بيضم الكابشن كامل.
CAPTION_BAND = 0.30
CORNER_W = 0.28    # عرض ركن العلامة المائية (يمين تحت)
CORNER_H = 0.16     # 115 بكسل في 720p: العلامة بقت فوق شريط الترجمة (y=h-th-72)
# مقاس على فيديو حقيقي: العلامة (fontsize 28، أبيض@0.7 على صندوق أسود@0.4)
# بتطلع 3.6 انتقال في الصف، والترجمة العريضة 4.9. الحد 4.0 كان فوق العلامة
# نفسها، فالفحص كان بيرفض فيديو سليم. 3.0 بيسيب العلامة تعدي والترجمة زي ما هي.
TRANS_MIN = 3.0    # متوسط الانتقالات في الصف عشان يعتبر نص
CAPTION_SHARE = 0.6
# بوابات الحرق (ترجمة وعلامة مائية) بتسأل «فيه حاجة محروقة هنا؟» مش «قد إيه
# حوافها كتير؟». تشغيل 142: الترجمة القصيرة (rows=22–39) كانت بتقع لأن
# edges/row 1.4–2.8 أقل من حد النص العام، وتشغيل 144: العلامة (rows=24،
# contrast=248) وقعت لنفس السبب (edges/row 2.1). الاتنين حبر باين فعلاً.
# المنطق المشترك في _burned_present تحت: صفوف فيها حبر + تباين حقيقي،
# وedges بيفضل في اللوج للتشخيص بس.
CAPTION_CONTRAST_MIN = 60     # شريط الترجمة: نص أبيض على باند أسود
WM_CONTRAST_MIN = 120         # العلامة: نص أبيض على صندوق أسود، تباينها عالي
BURNED_BRIGHT_MIN = 0.004    # فيه حبر فاتح فعلاً، مش خلفية سادة (سقف مفيش: العلامة على خلفية فاتحة برضه علامة)
WM_SHARE = 0.5     # يفشل بس لو العلامة غايبة عن معظم الإطارات
WM_THRESHOLD = 140  # العلامة أبيض@0.7 على صندوق أسود: تباينها أقل من نص الترجمة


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


def _burned_present(buf, w, h, min_rows, min_contrast, thr=200):
    """حاجة محروقة موجودة في الكروب؟ (ok, وصف للّوج).

    المقاسات: rows = صفوف فيها ٦ انتقالات على الأقل، يعني صف فيه حروف مش
    مجرد خلفية. contrast = مدى الفاتح/الغامق: الحبر الأبيض على باند أسود
    بيدي 240+، وخلفية ناعمة بيدي أقل بكتير.
    edges/row (كثافة) مش داخل القرار: بيقع لما الحاجة تاخد جزء صغير من
    ارتفاع الكروب أو تقع على خلفية ناعمة، وبيرتفع على خلفية مليانة تفاصيل
    من غير أي حبر — يعني بيفشل في الحالتين اللي بيهمونا.
    """
    if not buf:
        return False, "no pixels"
    bright, trans, rows = _text_stats(buf, w, h, thr=thr)
    contrast = max(buf) - min(buf)
    ok = (rows >= min_rows and contrast >= min_contrast and bright >= BURNED_BRIGHT_MIN)
    return ok, "rows=%d edges=%.1f contrast=%d bright=%.3f" % (rows, trans, contrast, bright)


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


def sample_times(total, count=12, start=0.05, end=0.95):
    """أوقات موزّعة على الفيديو كله، مش نقط متجمعة في النص."""
    if total <= 0 or count <= 0:
        return []
    if count == 1:
        return [total * (start + end) / 2.0]
    step = (end - start) / float(count - 1)
    return [total * (start + step * k) for k in range(count)]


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


RESIDUAL_FAIL_SECS = 5.0    # الفارق اللي فوقه القياس مش مقبول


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
    # الأرضية ٧٠٪ (duration_accept_share): فيديو أقصر من هدفه بينشر ويقول
    # الفرق، بدل ما البناء يوقف ويفضل المعاد من غير فيديو خالص.
    try:
        floor = float((cfg or {}).get("duration_accept_share", 0.70))
    except (TypeError, ValueError):
        floor = 0.70
    ok = floor <= ratio <= 1.30
    residual = d - target
    # المدة النهائية مقابل الهدف = نسبة مئوية زي ما كانت دايمًا: فيديو 113%
    # من هدفه طويل شوية مش عيب، والفرق بالثواني لوحده مش حكم.
    print("VERIFY duration: %.1fs vs target %.0fs (%+.1f%%, %+.1fs residual) %s"
          % (d, target, (ratio - 1) * 100, residual, "OK" if ok else "FAIL"),
          flush=True)
    if ok and ratio < 1.0:
        print("VERIFY duration: short of the target by %.1fs (%.0f%%, floor %.0f%%) - "
              "publishing anyway" % (target - d, ratio * 100, floor * 100), flush=True)
    # الحكم الخمس ثواني بتاع موديل السرعة: تنبؤ التعليق مقابل التعليق اللي
    # اتقاس، مش الفيديو مقابل هدفه. بيتطبع هنا وبيوقف إعادة ضبط الهدف،
    # ومابيسقطش الفيديو نفسه.
    try:
        model_res = float((job or {}).get("model_residual") or 0.0)
    except (TypeError, ValueError):
        model_res = 0.0
    if model_res > RESIDUAL_FAIL_SECS:
        print("VERIFY model residual: %.1fs > %.1fs MEASUREMENT FAILURE - the pace "
              "model is off, so the target stays unproven (the video's own length "
              "is judged by the percentage above)"
              % (model_res, RESIDUAL_FAIL_SECS), flush=True)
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
    """الترجمة مرسومة فعلاً جوه الصورة، مش بس مكتوبة في الكود.

    الفحص بيقرا إطارات من الفيديو النهائي نفسه: ملفات الـvtt بتتاكل في تمريرة
    الدمج، فالبحث عنها بعد البناء كان بيفشل دايمًا (false negative). اللي
    بيتقاس هنا هو البكسل اللي اتنشر فعلاً.
    """
    if not cfg.get("subs", True):
        print("VERIFY captions: disabled by config (subs=false) skipped", flush=True)
        return True
    try:
        total = _duration(path)
    except Exception:
        total = 0.0
    if total <= 0:
        print("VERIFY captions: no duration FAIL", flush=True)
        return False
    w = int(cfg.get("_vw") or 1280)
    h = int(cfg.get("_vh") or 720)
    band = int(h * CAPTION_BAND)
    need = max(6, int(band * 0.08))
    # أوقات الكيوبات نفسها: الشبكة الثابتة بتقع في الفواصل بين الكيوبات،
    # فبتعدّ غياب كابشن مش متوقع أصلًا على إنه فشل. الشبكة احتياطي بس.
    times = cue_times(job, work, 16) or sample_times(total, 16, 0.08, 0.97)
    hits, edges = 0, []
    misses = []
    for t in times:
        buf = _gray(path, t, w, band)
        ok_frame, detail = _burned_present(buf, w, band, need, CAPTION_CONTRAST_MIN)
        _bright, trans, _rows = _text_stats(buf, w, band)
        if ok_frame:
            hits += 1
            edges.append(trans)
        else:
            misses.append("%.1fs %s" % (t, detail))
    share = hits / float(len(times)) if times else 0.0
    ok = share >= CAPTION_SHARE
    print("VERIFY captions: %d/%d frames show burned text (%.0f%%), edges/row %.1f %s"
          % (hits, len(times), share * 100,
             (sum(edges) / len(edges)) if edges else 0.0,
             "OK" if ok else "FAIL"), flush=True)
    if misses:
        print("VERIFY captions: frames without text: %s" % "; ".join(misses[:4]),
              flush=True)
    return ok


def check_watermark(path, job, cfg):
    """العلامة المائية في ركنها في أغلب الإطارات، بتباين أقل وعيّنة أوسع."""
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
    total = len((job or {}).get("scenes") or [])
    if cropped:
        # السطر ده كان بيقول «(clean)» والرقم 5 من 13 مش clean: معناه الفالباك
        # هو اللي عمل الفيديو، يعني Cloudflare وقع أو حصته خلصت.
        print("VERIFY watermark: %d%s scenes use cropped fallback images - the "
              "fallback carried the video, not the main provider"
              % (cropped, "/%d" % total if total else ""), flush=True)
    try:
        total = _duration(path)
    except Exception:
        total = 0.0
    if total <= 0:
        print("VERIFY watermark: no duration FAIL", flush=True)
        return False
    w = int(cfg.get("_vw") or 1280)
    h = int(cfg.get("_vh") or 720)
    # شريط الركن: في 720p كان 115 بكسل بالظبط على حد صندوق العلامة، فأي فرق
    # بسيط في مقاس الخط يقلب الفحص. أقل ارتفاع 130 بكسل بيدي هامش آمن،
    # وفي 1080p الأرقام زي ما هي (172 بكسل).
    cw, ch = int(w * CORNER_W), max(20, int(h * CORNER_H), 130)
    need = max(4, int(ch * 0.12))
    times = sample_times(total, 12, 0.05, 0.95)
    hits, seen, missed = 0, [], []
    for t in times:
        buf = _gray(path, t, cw, ch)
        ok_frame, detail = _burned_present(buf, cw, ch, need, WM_CONTRAST_MIN,
                                           thr=WM_THRESHOLD)
        seen.append("%.1fs %s" % (t, detail))
        if ok_frame:
            hits += 1
        else:
            missed.append("%.1fs %s" % (t, detail))
    share = hits / float(len(times)) if times else 0.0
    ok = share >= WM_SHARE
    print("VERIFY watermark: %d/%d frames show it in the corner (%.0f%%) %s"
          % (hits, len(times), share * 100, "OK" if ok else "FAIL"), flush=True)
    print("VERIFY watermark: %s" % "; ".join(seen[:6]), flush=True)
    # الفريمات اللي فشلت هي المهمة وقت الفشل، وكانت مش بتتطبع: run 144 قال
    # 4/12 وطبع أول ٦ (كلهم ناجحين)، فماكانش ممكن نعرف السبب من اللوج.
    if missed:
        print("VERIFY watermark: frames without it: %s"
              % "; ".join(missed[:6]), flush=True)
    return ok


def _image_source(scene):
    """مصدر ميديا المشهد: اللي الكود سجّله، وإلا من fallback_image القديم."""
    src = str((scene or {}).get("image_source") or "").strip()
    if src:
        return src
    fb = str((scene or {}).get("fallback_image") or "").strip()
    if fb in ("crop", "pollinations"):
        return "pollinations"
    if fb == "backdrop":
        return "backdrop"
    return "unknown"


def check_scene_images(job, work=None, cfg=None):
    """مفيش صورتين متطابقتين في نفس الفيديو، والتقرير بيقول كل صورة جت منين.

    الفحص بيبص على ملفات المشاهد نفسها في work (مش على سجل في الذاكرة)،
    فبيشتغل حتى لو الحالة جت من ملف. صورة مطابقة للتانية = فشل: ده بالظبط
    اللي كان بيخلي الفيديو شكله مكرر. لقطة قريبة (نفس المكان بقص مختلف) = تحذير.
    """
    work = work or config.WORK
    cfg = config.CFG if cfg is None else cfg
    scenes = (job or {}).get("scenes") or []
    tally = {}
    for sc in scenes:
        src = _image_source(sc)
        tally[src] = tally.get(src, 0) + 1
    if scenes:
        print("VERIFY images: %d scenes, sources: %s"
              % (len(scenes),
                 ", ".join("%s=%d" % (k, tally[k]) for k in sorted(tally))),
              flush=True)
    # بصمات الملفات الموجودة فعلاً
    items = []
    for i in range(len(scenes)):
        p = os.path.join(work, "%d.jpg" % i)
        if not (os.path.isfile(p) and os.path.getsize(p) > 5000):
            continue
        fp = scene_variety.fingerprint(p)
        if fp:
            items.append((i, fp[0], fp[1]))
    same_limit, near_limit = scene_variety.limits(cfg)
    identical, near = [], []
    for a in range(len(items)):
        i, sha_i, hash_i = items[a]
        for c in range(a + 1, len(items)):
            j, sha_j, hash_j = items[c]
            if sha_i == sha_j:
                identical.append((i, j, "same file"))
                continue
            d = scene_variety.distance(hash_i, hash_j)
            if d <= same_limit:
                identical.append((i, j, "fingerprint distance %d" % d))
            elif d <= near_limit:
                near.append((i, j, d))
    if identical:
        # القاعدة اللي عبود حددها: النشر ميتوقفش. التكرار البصري مش كارثة،
        # فهو تحذير افتراضيًا (image_duplicate_fail=true بيرجّعه فشل).
        fail = str(cfg.get("image_duplicate_fail", False)).strip().lower() in (
            "1", "true", "yes", "on")
        print("VERIFY images: %d pair(s) of scenes use the same picture: %s %s"
              % (len(identical),
                 "; ".join("scene %d == scene %d (%s)" % (i + 1, j + 1, why)
                           for i, j, why in identical[:5]),
                 "FAIL" if fail else "WARN (image_duplicate_fail=false: publishing anyway)"),
              flush=True)
        if fail:
            return False
    if near:
        print("VERIFY images: %d pair(s) are nearly the same shot (different crop): %s"
              % (len(near),
                 "; ".join("scene %d ~ scene %d (distance %d)" % (i + 1, j + 1, d)
                           for i, j, d in near[:5])), flush=True)
    if not identical and items:
        print("VERIFY images: %d scene image(s), no two the same OK" % len(items),
              flush=True)
    return True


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
        ("images", check_scene_images(job, work, cfg)),
    ]
    bad = [name for name, ok in checks if not ok]
    if bad:
        raise PermanentError("فيديو ناقص: " + "، ".join(bad)
                             + " (راجع سطور VERIFY فوق)")
    # فحوص إضافية تشخيصية فقط: لا توقف النشر تلقائيًا بسبب black/freeze
    # المحتملين في مشهد مقصود (مثل انتقال أو لقطة ثابتة).
    if cfg.get("media_quality_diagnostics", True):
        try:
            from autovideo.media.quality import analyze_video
            report = analyze_video(path)
            if report.get("ok"):
                print("VERIFY media-quality: black=%d freeze=%d (diagnostic only)"
                      % (len(report.get("black_segments", [])),
                         len(report.get("freeze_segments", []))), flush=True)
                for item in (report.get("black_segments", []) +
                             report.get("freeze_segments", []))[:8]:
                    print("VERIFY media-quality: %s %.2f-%.2fs"
                          % (item["kind"], item["start"], item["end"]), flush=True)
            else:
                print("VERIFY media-quality: unavailable: %s"
                      % report.get("error", "unknown"), flush=True)
        except Exception as exc:
            print("VERIFY media-quality: diagnostic error: %s" % str(exc)[:180],
                  flush=True)
    print("VERIFY: all checks passed (%dx%d)" % (w, h), flush=True)
    return True
