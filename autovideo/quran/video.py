"""فيديو تلاوة: خلفية + نص الآية + الصوت، ثم النشر."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

from PIL import ImageFont

from autovideo import config, media_licenses, notify, tiktok_pause
from autovideo.media import quran_font
from autovideo.publish import facebook, instagram, youtube
from autovideo.quran import bg as quran_bg
from autovideo.quran import mp3quran, pick, text as quran_text
from autovideo.script import title_rules

UA = "Mozilla/5.0 (Linux; Android 14) Chrome/120 Mobile Safari/537.36"
W, H = 1280, 720
WORK = os.path.join(config.BASE, "work", "quran")
LOCK_FILE = os.path.join(config.BASE, ".quran_video_lock")
TIKTOK_DESC = os.path.join(config.BASE, "tiktok_quran_desc.txt")

NOTE = [
    "بَعِيدًا عَنِ المُحْتَوَى العِلْمِيِّ لِلصَّفْحَةِ",
    "نَنْشُرُ يَوْمِيًّا صَبَاحًا وَمَسَاءً القُرْآنَ الكَرِيمَ",
    "صَدَقَةً جَارِيَةً عَلَى أَرْوَاحِنَا وَأَرْوَاحِ المُسْلِمِينَ",
    "وَنَنْشُرُ رِيلز يَوْمِيًّا لِتَذْكِيرِكُمْ بِالأَذْكَارِ",
    "حَفِظَكُمُ اللهُ وَرَعَاكُمْ",
    "لِيَكُونَ المُحْتَوَى عِلْمًا نَافِعًا إِنْ شَاءَ اللهُ",
]

REC_NAMES = {"Abdul_Basit_Murattal_192kbps": "الشيخ عبدالباسط عبدالصمد (مرتل)",
             "Abdul_Basit_Mujawwad_128kbps": "الشيخ عبدالباسط عبدالصمد (مجوّد)",
             "Husary_128kbps": "الشيخ محمود خليل الحصري",
             "Minshawy_Murattal_128kbps": "الشيخ محمد صديق المنشاوي",
             "Maher_AlMuaiqly_64kbps": "الشيخ ماهر المعيقلي",
             "Alafasy_128kbps": "الشيخ مشاري العفاسي"}

ASS_HEAD = ["[Script Info]", "ScriptType: v4.00+", "PlayResX: %d" % W, "PlayResY: %d" % H,
            "WrapStyle: 0", "", "[V4+ Styles]",
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,"
            "BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,"
            "Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding"]
ASS_EVENTS = ["[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text"]


def get(url, opener=None):
    opener = opener or (lambda u: urllib.request.urlopen(u, timeout=90))
    return opener(urllib.request.Request(url, headers={"User-Agent": UA})).read()


def find_font(base=None):
    base = base or config.BASE
    c = [os.path.join(base, "font.ttf")]
    c += sorted(glob.glob("/system/fonts/*Naskh*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Arabic*Bold*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
    for f in c:
        if os.path.exists(f):
            return f
    raise SystemExit("no arabic font found")


def family(font_path):
    return ImageFont.truetype(font_path, 20).getname()[0]


def _end(dur):
    return "%d:%02d:%05.2f" % (dur // 3600, dur % 3600 // 60, dur % 60)


def note_ass(path, dur, font_family):
    lines = [re.sub(r"[^\u0600-\u06FF\s]", "", l).strip() for l in NOTE]
    rows = ASS_HEAD + [
        "Style: note,%s,40,&H00FFFFFF,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,3,2,5,80,80,40,1"
        % font_family, ""] + ASS_EVENTS + [
        "Dialogue: 0,0:00:00.00,%s,note,,0,0,0,,%s" % (_end(dur), "\\N\\N".join(lines))]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")


def make_ass(text, title, num, path, dur, font_family, note=False):
    """نص الآية بالتشكيل فوق الخلفية (libass بيشكّل العربي صح)."""
    if note:
        return note_ass(path, dur, font_family)
    n = len(text)
    size = 66 if n < 90 else 56 if n < 180 else 46 if n < 350 else 36 if n < 650 else 28
    style = "Style: %s,%s,%d,%s,&H000000FF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,3,2,%d,90,90,%d,1"
    rows = ASS_HEAD + [
        style % ("ayah", font_family, size, "&H00FFFFFF", 5, 40),
        style % ("title", font_family, 38, "&H0037AFD4", 8, 35),
        style % ("num", font_family, 32, "&H0037AFD4", 2, 35), ""] + ASS_EVENTS
    for st, t in (("title", title), ("ayah", text), ("num", "آية %d" % num)):
        t = t.replace("\ufeff", "").replace("{", "(").replace("}", ")").strip()
        rows.append("Dialogue: 0,0:00:00.00,%s,%s,,0,0,0,,{\\fad(300,300)}%s" % (_end(dur), st, t))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(rows) + "\n")


def duration(path, runner=subprocess.run):
    out = runner(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                  "-of", "csv=p=0", path], check=True, capture_output=True, text=True).stdout
    return float(out.decode().strip() if isinstance(out, bytes) else out.strip())


def make_segment(bg, kind, mp3, ass, seg, dur, fontdir, runner=subprocess.run):
    shade = "drawbox=x=0:y=0:w=iw:h=ih:color=black@0.35:t=fill"
    tail = "%s,ass=%s:fontsdir=%s,format=yuv420p" % (shade, ass, fontdir)
    if kind == "video":
        src = ["-stream_loop", "-1", "-i", bg]
        vf = ("scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d,fps=25,%s"
              % (W, H, W, H, tail))
    else:
        src = ["-i", bg]
        frames = int(dur * 25) + 2
        vf = ("scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
              "zoompan=z='1+0.15*on/%d':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=%d:s=%dx%d:fps=25,%s"
              % (frames, frames, W, H, tail))
    runner(["ffmpeg", "-nostdin", "-y", "-loglevel", "error"] + src + ["-i", mp3,
            "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-af", "apad", "-t", "%.2f" % dur,
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", "25",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", seg], check=True)


def fb_upload(path, title, desc, cfg=None, log=print):
    """True نجح، "skipped" لو فيسبوك مقفول بالإعداد، False فشل حقيقي."""
    if not facebook.enabled_for("quran"):
        log(facebook.route_skip_line("quran"))
        return "skipped"
    try:
        job = {"title": title, "description": desc, "fb_upload_uncertain": False}
        return bool(facebook.upload_facebook(job, path, st=None, cfg=cfg, route="quran"))
    except Exception as e:
        log("FB UPLOAD ERROR: %s" % repr(e)[:300])
        return False


def yt_upload(path, title, desc, cfg=None, log=print):
    try:
        job = {"title": title, "description": desc, "tags": [], "yt_upload_uncertain": False}
        return bool(youtube.upload_youtube(job, path, st=None, cfg=cfg))
    except Exception as e:
        log("YT UPLOAD ERROR: %s" % repr(e)[:300])
        return False


def ig_upload(path, title, caption=None, cfg=None, log=print):
    try:
        job = {"title": title, "description": caption or title, "hashtags": []}
        return bool(instagram.upload_instagram(job, path, st=None, cfg=cfg))
    except Exception as e:
        log("IG ERROR: %s %s" % (type(e).__name__, str(e)[:400]))
        return False


def tt_upload(path, desc, runner=subprocess.run, log=print, desc_path=None):
    try:
        df = desc_path or TIKTOK_DESC
        with open(df, "w", encoding="utf-8") as f:
            f.write(desc[:150])
        r = runner([sys.executable, "-u", os.path.join(config.BASE, "autovideo/publish/tiktok_cli.py"),
                    path, df], capture_output=True, text=True, timeout=3600)
        out = (r.stdout or "") + (r.stderr or "")
        log("TT: %s %s" % (r.returncode,
                           out.strip()[-150:].replace("\n", " | ")))
        match = re.search(r"publish_id:\s*(\S+)", out)
        return match.group(1) if r.returncode == 0 and match else False
    except Exception as e:
        log("TT failed: %s" % repr(e)[:120])
        return False


def build(s, a1, a2, rec, flags=(), out="", cfg=None, runner=subprocess.run,
          opener=None, log=print, font_path=None, work=None, save_dir=None,
          uploaders=None, now=None):
    """يبني الفيديو وينشره. بيرجع dict فيه المسار والنتائج."""
    cfg = config.CFG if cfg is None else cfg
    work = work or WORK
    os.makedirs(work, exist_ok=True)
    # خط واحد مثبّت بالهاش بدل أي خط بيلاقيه على الجهاز: الـrunner مالوش خط
    # عربي، وlibass بيبدّل الخط بالسكوت لما الخط مايغطيش علامات المصحف - وده
    # اللي طلّع مربعات فاضية في فيديو قرآن اتنشر. سطر الخط بيتطبع كل مرة.
    font_path = font_path or quran_font.ensure(base=config.BASE, log=log)
    quran_font.describe(font_path, log=log)
    font_family = family(font_path)
    fontdir = os.path.join(work, "fonts")

    if a2 < a1 or a2 - a1 + 1 > 15:
        raise SystemExit("max 15 ayat and to>=from")

    rec_item, rec_timing = mp3quran.validate_range(rec, s, a1, a2)
    who = rec_item["reciter"] + " (" + rec_item["rewaya"] + ")"
    data = json.loads(get("https://api.alquran.cloud/v1/surah/%d/quran-uthmani" % s,
                          opener))["data"]
    title = data["name"]
    ayat = {x["numberInSurah"]: x["text"] for x in data["ayahs"]}
    if a1 < 1 or a2 not in ayat:
        raise SystemExit("ayah out of range, surah has %d" % len(ayat))

    os.makedirs(fontdir, exist_ok=True)
    shutil.copyfile(font_path, os.path.join(fontdir, os.path.basename(font_path)))

    ledger_id = media_licenses.new_video_id()

    def record_background(asset):
        asset.update({"topic": title, "surah": s, "ayah_from": a1, "ayah_to": a2,
                      "media_ledger_id": ledger_id})
        media_licenses.record_asset(ledger_id, asset)

    backgrounds = quran_bg.pick(cfg, a2 - a1 + 1, work, asset_callback=record_background)

    segs = []
    for i, n in enumerate(range(a1, a2 + 1)):
        txt = ayat[n].replace("\ufeff", "")
        if n == 1 and s not in (1, 9):
            txt = " ".join(txt.split()[4:])
        mp3 = mp3quran.clip_ayah(rec_item, s, n, rec_timing, work)
        ass = "%s/%03d%03d.ass" % (work, s, n)
        seg = "%s/%03d%03d.mp4" % (work, s, n)
        audio_url = rec_item["server"] + "%03d.mp3" % s

        media_licenses.record_asset(ledger_id, {
            "asset_type": "audio", "role": "quran_recitation", "provider": "mp3quran",
            "source_id": "mp3q:%d:%03d:%03d" % (rec_item["id"], s, n),
            "source_url": audio_url, "download_url": audio_url,
            "reciter_id": rec_item["reciter_id"], "recording_id": rec_item["id"],
            "reciter_name": who, "riwaya": rec_item["rewaya"], "local_file": mp3,
            "surah": s, "ayah": n, "license_status": "review_required",
            "rights_note": "مصدر التسجيل MP3Quran؛ لم يتم التحقق من ترخيص إعادة النشر. "
                           "ذكر المصدر ليس إثباتًا للإذن.",
        })

        dur = duration(mp3, runner) + 0.4
        # مربع فاضي واحد في آية = الفيديو مايطلعش. الفحص قبل الرسم، مش بعده.
        quran_font.check_text(font_path, txt, log=log)
        make_ass(txt, title, n, ass, dur, font_family, note="--note" in flags)
        bg, kind = backgrounds[i % len(backgrounds)]
        make_segment(bg, kind, mp3, ass, seg, dur, fontdir, runner)
        segs.append(seg)
        log("ayah %d done" % n)

    lst = os.path.join(work, "list.txt")
    with open(lst, "w") as f:
        f.write("".join("file '%s'\n" % x for x in segs))
    if not out:
        d = work if "--nosave" in flags else (save_dir or os.path.expanduser("~/storage/movies"))
        os.makedirs(d, exist_ok=True)
        out = "%s/quran_%d_%d-%d_%s.mp4" % (d, s, a1, a2,
                                            time.strftime("%H%M", time.localtime(now) if now else time.localtime()))
    runner(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
            "-c", "copy", out], check=True)
    log("OUT: %s" % out)

    ptitle = "%s | الآيات %d-%d | %s" % (title, a1, a2, who)
    # نفس قاعدة العناوين: القوسين والرقم موجودين في الصيغة دي، ولو العنوان
    # طلع أقصر من الحد الأدنى بنكمّله بوصف قصير بدل ما يعدي ناقص.
    if not title_rules.ok(ptitle):
        ptitle = (ptitle + " | تلاوة خاشعة")[:title_rules.MAX_CHARS].strip()
    pdesc = quran_text.build_description(title, a1, a2, who, "MP3Quran")
    tdesc = quran_text.short_description(title, a1, a2, who)
    igcap = quran_text.ig_caption(title, a1, a2, who)

    flags = list(flags)
    try:
        if "--ig" in flags and duration(out, runner) > 58:
            flags.remove("--ig")
            log("IG SKIPPED: الفيديو أطول من 90 ثانية")
    except Exception as e:
        log("IG length check failed: %s" % repr(e)[:100])

    # الإيقاف الصريح فقط يشيل تيك توك قبل المحاولة؛ الافتراضي مسودة إنبوكس.
    if "--tt" in flags and tiktok_pause.paused(log):
        flags.remove("--tt")

    up = uploaders or {}
    results = []
    if "--fb" in flags:
        results.append(up.get("fb", fb_upload)(out, ptitle, pdesc))
    if "--yt" in flags:
        results.append(up.get("yt", yt_upload)(out, ptitle, pdesc))
    if "--tt" in flags:
        results.append(up.get("tt", tt_upload)(out, tdesc))
    if "--ig" in flags:
        results.append(up.get("ig", ig_upload)(out, ptitle, igcap))

    for f in segs + [b for b, _ in backgrounds]:
        try:
            os.remove(f)
        except OSError:
            pass

    if "--nosave" in flags and results and all(results):
        try:
            os.remove(out)
        except OSError:
            pass

    names = [n for k, n in (("fb", "فيسبوك"), ("yt", "يوتيوب"), ("tt", "تيك توك"),
                            ("ig", "إنستجرام")) if "--" + k in flags]
    # التخطي مش فشل: منصة مقفولة بالإعداد بتتسجل SKIPPED، والفشل الحقيقي بس
    # هو اللي بيتسجل FAILED وبيبعت إشعار.
    skipped = [n for n, ok in zip(names, results) if ok == "skipped"]
    failed = [n for n, ok in zip(names, results) if not ok and ok != "skipped"]

    if failed and "--nosave" in flags and os.path.exists(out):
        d = save_dir or os.path.expanduser("~/storage/movies")
        os.makedirs(d, exist_ok=True)
        out = shutil.move(out, os.path.join(d, os.path.basename(out)))

    if results and not any(results):
        notify.notify("❌ فشل رفع فيديو القرآن على: " + "، ".join(failed)
                      + " - الفيديو محفوظ في Movies", "", level="error")
        log("FAILED: كل الرفع فشل، الفيديو موجود في %s" % out)
        return {"out": out, "results": results, "failed": failed, "exit": 2}

    order = [p for p in ("fb", "yt", "tt", "ig") if "--" + p in flags]
    res = dict(zip(order, results))
    try:
        _record_history({
            "id": int(time.time()), "date": time.strftime("%Y-%m-%d %H:%M"),
            "title": ptitle, "topic": ptitle, "scenes": a2 - a1 + 1,
            "yt": "ok" if res.get("yt") else None,
            "fb": ("skipped" if res.get("fb") == "skipped"
                   else ("ok" if res.get("fb") else None)),
            "tt": res.get("tt") if isinstance(res.get("tt"), str) else bool(res.get("tt")),
            "tiktok_draft_id": res.get("tt") if isinstance(res.get("tt"), str) else None,
            "ig": bool(res.get("ig")),
            "want": {"yt": "yt" in order, "fb": "fb" in order,
                     "tt": "tt" in order, "ig": "ig" in order},
            "platform_copy": {
                "youtube": {"title": ptitle, "description": pdesc, "tags": []},
                "facebook": {"title": ptitle, "description": pdesc},
                "instagram": {"caption": igcap},
                "tiktok": {"text": tdesc}},
            "saved": out if os.path.exists(out) else None, "quran": True,
            "kind": ((os.environ.get("AV_SLOT_KEY") or _slot_key("quran"))
                     if any(results) else None),
            "q": {"surah": s, "from": a1, "to": a2, "reciter": rec},
        })
    except Exception as e:
        log("history failed: %s" % repr(e)[:100])

    if any(results):
        try:
            pick.add_hist(s, a1, a2, rec)
        except Exception as e:
            log("history failed: %s" % repr(e)[:100])

    try:
        media_licenses.finalize_video(ledger_id, {
            "content_type": "quran_video", "title": ptitle, "surah_number": s,
            "surah_name": title, "ayah_from": a1, "ayah_to": a2,
            "reciter_id": rec, "reciter_name": who,
            "output_path": out if os.path.exists(out) else None,
            "requested_platforms": order, "upload_results": res,
        })
        log("Media rights ledger finalized")
    except Exception as e:
        log("Media ledger finalize failed; pending recovery: %s" % repr(e)[:120])

    if skipped:
        log("UPLOAD SKIPPED: %s | مقفول بالإعداد، مش فشل" % "، ".join(skipped))
    if failed:
        log("UPLOAD FAILED: %s | الفيديو: %s" % ("، ".join(failed), out))
        notify.notify("⚠️ فيديو القرآن: فشل الرفع على " + "، ".join(failed)
                      + " - ارفعه يدوي من Movies", "", level="error")
    elif any(ok for ok in results if ok != "skipped"):
        notify.notify("✅ فيديو القرآن جاهز: %s (آية %d-%d)" % (title, a1, a2), "")
    log("DONE")
    return {"out": out, "results": results, "failed": failed, "exit": 0}


def _slot_key(kind="quran"):
    """مفتاح السلوت اللي الفيديو ده بيتحسب عليه في السجل (kind@HH:MM)."""
    from autovideo import history
    return history.slot_key(kind)


def _record_history(rec, path=None):
    from autovideo import history
    path = path or history.HIST_FILE
    try:
        hist = history.load(path)
    except Exception:
        hist = []
    hist.append(rec)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(hist[-300:], f, ensure_ascii=False)


def main(argv=None, **kw):
    try:
        import fcntl
    except ImportError:  # ويندوز
        from autovideo.compat import fcntl_shim as fcntl
    argv = sys.argv[1:] if argv is None else argv
    lock = open(LOCK_FILE, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("فيه فيديو قرآن تاني شغال دلوقتي", flush=True)
        return 3

    flags = [x for x in argv if x.startswith("--")]
    if "--note" in flags:
        os.environ["AV_NOTE"] = "1"
    args = [x for x in argv if not x.startswith("--")]
    s, a1, a2, rec = int(args[0]), int(args[1]), int(args[2]), args[3]
    out = args[4] if len(args) > 4 else ""
    r = build(s, a1, a2, rec, flags, out, **kw)
    return r["exit"]


def cli():
    try:
        code = main()
    except BaseException as e:
        if not (isinstance(e, SystemExit) and e.code in (2, 3)):
            notify.notify("❌ فشل فيديو القرآن: " + repr(e)[:150], "", level="error")
        raise
    sys.exit(code)


if __name__ == "__main__":
    cli()
